import re
from datetime import datetime, timedelta

import pytest
from django.contrib.auth.models import Group
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from inbox_calls import (
    accepted_by,
    expired_after_an_acceptance,
    forwarded_by_the_reader,
    refused_at_arrival,
    refused_before_the_forward,
    waiting_again,
)
from inbox_helpers import arrive, url
from requesters import make_known
from rules import rule_in_force
from tools import allow_decisions, client_of, person, reviewed_tool, search_tool, staff

from reststroke.calls.decisions import decide
from reststroke.calls.forwards import forward_call
from reststroke.models import (
    Call,
    CallRight,
    Decision,
    Rule,
    Tool,
)
from reststroke.pages.decision_view import (
    EARLIER_CALLS_SHOWN,
    build_decision_view,
    time_text,
)
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

REFUSE = Decision.Outcome.REFUSED
RULE = object()
HIDDEN_ROW = "Un appel que vous ne pouvez pas voir."


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    return make_known(tool, call_right=False)


@pytest.fixture
def decider(tool):
    return person("decider", tool)


def forwarded_by_a_rule(known, tool, decider):
    group = Group.objects.create(name="callers")
    CallRight.objects.create(tool=tool, group=group)
    known.groups.add(group)
    rule_in_force(tool, Rule.Effect.ACCEPT)
    call = arrive(answer="yes")
    assert forward_call(call.pk)[0].status == CallStatus.FORWARDED
    return call


def refused_by_another_person(known, tool, decider):
    call = arrive()
    decide(
        call,
        person("other", tool),
        REFUSE,
        "Too late",
        fingerprint=call.compute_fingerprint(),
        reason_code="other",
    )
    return call


def pending_again_after_a_change(known, tool, decider):
    call = arrive()
    accepted_by(call, decider)
    waiting_again(call)
    return call


def earlier_calls_of(reader, call):
    response = client_of(reader).get(url("decision", call))
    return response.context["decision_view"].earlier_calls


@pytest.mark.parametrize(
    ("build", "status", "by"),
    [
        (forwarded_by_a_rule, "Transmis · Pas encore signalé", RULE),
        (forwarded_by_the_reader, "Transmis · Pas encore signalé", "decider (vous)"),
        (refused_by_another_person, "Refusé", "other"),
        (refused_at_arrival, "Refusé", ""),
        (refused_before_the_forward, "Refusé", ""),
        (expired_after_an_acceptance, "Expiré", ""),
        (pending_again_after_a_change, "En attente", ""),
    ],
    ids=lambda case: getattr(case, "__name__", None),
)
def test_a_row_gives_the_status_and_who_decided_only_when_a_decision_gave_the_status(
    known, tool, decider, build, status, by
):
    viewed = arrive()
    earlier = build(known, tool, decider)
    Call.objects.filter(pk=earlier.pk).update(
        created_at=viewed.created_at - timedelta(seconds=1)
    )
    if by is RULE:
        by = f"règle {Rule.objects.get().pk}, version 1"

    [row] = earlier_calls_of(decider, viewed)

    assert (row.status, row.decided_by) == (status, by)


def test_the_admin_page_lists_the_earlier_calls_oldest_first_then_this_call(
    known, tool
):
    reader = staff("reader", ("view_call",))
    allow_decisions(reader, tool)
    first = arrive()
    decide(
        first,
        person("other", tool),
        REFUSE,
        "no",
        fingerprint=first.fingerprint,
        reason_code="other",
    )
    arrive()
    arrive(session_reference="session-2")
    viewed = arrive()
    arrive()

    response = client_of(reader).get(
        reverse("admin:reststroke_call_refuse", args=[viewed.pk])
    )
    page = response.content.decode()
    sections = page.partition('<ol class="reststroke-sections">')[2].split("<li>")[1:]
    rows = response.context["decision_view"].earlier_calls

    assert [row.status for row in rows] == ["Refusé", "En attente"]
    assert len(sections) == 7
    assert "Appels précédents de cette session" in sections[2]
    assert "<th>décidé par</th>" in sections[2]
    assert (
        sections[2].index("Refusé")
        < sections[2].index("En attente")
        < sections[2].index("cet appel")
    )


def test_the_inbox_session_lists_the_calls_before_then_this_call_then_the_calls_after(
    known, tool
):
    reader = person("reader", tool)
    other = person("other", tool)
    first = arrive()
    decide(
        first, other, REFUSE, "no", fingerprint=first.fingerprint, reason_code="other"
    )
    arrive()
    arrive(session_reference="session-2")
    viewed = arrive()
    later = arrive()
    decide(
        later, other, REFUSE, "no", fingerprint=later.fingerprint, reason_code="other"
    )

    response = client_of(reader).get(url("decision", viewed))
    page = response.content.decode()
    view = response.context["decision_view"]
    trail = page.partition('<details class="reststroke-trail"')[2].partition(
        "</details>"
    )[0]

    assert [row.status for row in view.earlier_calls] == ["Refusé", "En attente"]
    assert [row.status for row in view.later_calls] == ["Refusé"]
    assert [row.refused for row in view.later_calls] == [True]
    assert trail.count("<p><span>") == 3
    assert (
        trail.index("Refusé")
        < trail.index("En attente")
        < trail.index("Cet appel")
        < trail.rindex("Refusé")
    )
    assert " open" in page.partition('<details class="reststroke-trail"')[2][:20]


def test_a_row_names_the_requester_only_when_it_differs_from_this_call(known, decider):
    arrive()
    Call.objects.update(requester=person("other-requester"))
    arrive()

    rows = earlier_calls_of(decider, arrive())

    assert [row.requester for row in rows] == ["other-requester", ""]


def test_a_row_of_a_removed_tool_shows_the_names_copied_on_the_call(known, tool):
    arrive()
    viewed = arrive()
    Tool.objects.filter(pk=tool.pk).delete()
    reader = staff("reader", ("view_call",))

    [row] = build_decision_view(Call.objects.get(pk=viewed.pk), reader).earlier_calls

    assert (row.visible, row.name) == (True, "docs/search")


def test_the_rows_hide_a_call_that_the_reader_may_not_see(known, tool):
    other_tool = reviewed_tool(server="mail", name="send", arguments=tool.arguments)
    reader = person("reader", tool)
    secret = arrive()
    decide(
        secret,
        person("refuser-4c1d", tool),
        REFUSE,
        "reason-4c1d",
        fingerprint=secret.compute_fingerprint(),
        reason_code="other",
    )
    # The groups that may decide are listed on the page by design: rename the
    # group of the refuser so that its name does not stand for the person.
    Group.objects.filter(name="refuser-4c1d-group").update(name="deciders")
    hidden_at = timezone.now().replace(year=2001, month=2, day=3)
    Call.objects.filter(pk=secret.pk).update(
        tool=other_tool,
        tool_name="send-4c1d",
        server_name="mail-4c1d",
        requester=person("requester-4c1d"),
        created_at=hidden_at,
    )

    page = client_of(reader).get(url("decision", arrive())).content.decode()

    assert HIDDEN_ROW in page
    for leaked in (
        "send-4c1d",
        "mail-4c1d",
        "requester-4c1d",
        "refuser-4c1d",
        "reason-4c1d",
        "Refusé",
        time_text(hidden_at),
    ):
        assert leaked not in page


def test_a_refusal_of_a_call_that_the_reader_may_not_see_gives_no_earlier_refusal(
    known, tool
):
    hidden = arrive()
    decide(
        hidden,
        person("refuser-9e2b", tool),
        REFUSE,
        "reason-9e2b",
        fingerprint=hidden.compute_fingerprint(),
        reason_code="other",
    )
    Tool.objects.filter(pk=tool.pk).delete()
    new_tool = search_tool()
    reader = person("reader", new_tool)

    page = client_of(reader).get(url("decision", arrive())).content.decode()

    assert HIDDEN_ROW in page
    assert "Refus précédents de cet outil dans cette session" not in page
    assert "reason-9e2b" not in page


@pytest.mark.parametrize(
    ("earlier", "shown", "older_line"),
    [(EARLIER_CALLS_SHOWN, 20, False), (EARLIER_CALLS_SHOWN + 1, 20, True)],
)
def test_the_twenty_latest_earlier_calls_show_with_the_line_of_older_ones(
    known, decider, earlier, shown, older_line
):
    calls = [arrive() for _ in range(earlier)]
    Call.objects.filter(pk=calls[0].pk).update(tool_name="oldest-7f3a")

    response = client_of(decider).get(url("decision", arrive()))

    page = response.content.decode()
    names = [row.name for row in response.context["decision_view"].earlier_calls]
    assert len(names) == shown
    assert ("docs/oldest-7f3a" in names) is not older_line
    assert ("Des appels plus anciens ne sont pas montrés." in page) is older_line


def test_the_session_title_counts_the_other_calls_and_a_row_gives_its_hour_and_the_sentence(
    known, tool, decider
):
    Tool.objects.filter(pk=tool.pk).update(what_it_does="Searches the docs.")
    old, recent, shown = arrive(), arrive(), arrive()
    noon = timezone.make_aware(datetime(2026, 6, 15, 12, 0))
    Call.objects.filter(pk=old.pk).update(created_at=noon - timedelta(days=2))
    Call.objects.filter(pk=recent.pk).update(created_at=noon - timedelta(seconds=1))
    Call.objects.filter(pk=shown.pk).update(created_at=noon)

    response = client_of(decider).get(url("decision", shown))

    page = response.content.decode()
    old_row, recent_row = response.context["decision_view"].earlier_calls
    assert "Session nommée par l’agent\u00a0: 2 autres appels" in page
    old.refresh_from_db()
    assert old_row.hour == time_text(old.created_at)
    assert old_row.hour != recent_row.hour
    assert re.fullmatch(r"\d{2}:\d{2}", recent_row.hour)
    assert [old_row.sentence, recent_row.sentence] == ["Searches the docs"] * 2
    assert f"<span>{old_row.hour}</span> Searches the docs" in page


def test_a_row_of_the_session_gives_the_name_of_the_tool_when_nobody_wrote_its_sentence(
    known, tool, decider
):
    arrive()

    response = client_of(decider).get(url("decision", arrive()))

    assert (
        "Session nommée par l’agent\u00a0: 1 autre appel" in response.content.decode()
    )
    [row] = response.context["decision_view"].earlier_calls
    assert row.sentence == "docs/search"


def test_no_other_call_in_the_session_shows_no_session_on_the_inbox_page(
    known, decider
):
    page = client_of(decider).get(url("decision", arrive())).content.decode()

    assert "reststroke-trail" not in page


def test_the_view_makes_no_query_per_earlier_call_or_per_tool(known, tool, decider):
    arrive()
    viewed = arrive()
    with CaptureQueriesContext(connection) as one:
        build_decision_view(viewed, decider)
    for name in ("one", "two", "three"):
        other = reviewed_tool(server="mail", name=name, arguments=tool.arguments)
        earlier = arrive()
        Call.objects.filter(pk=earlier.pk).update(tool=other, tool_name=name)
    viewed = arrive()
    with CaptureQueriesContext(connection) as four:
        assert len(build_decision_view(viewed, decider).earlier_calls) == 5

    assert len(four) == len(one)


def test_the_boxes_of_the_earlier_tables_are_named_on_the_admin_page(known, tool):
    reader = staff("reader", ("view_call",))
    allow_decisions(reader, tool)
    other = person("other", tool)
    first = arrive()
    decide(
        first, other, REFUSE, "no", fingerprint=first.fingerprint, reason_code="other"
    )
    second = arrive()
    decide(
        second,
        other,
        REFUSE,
        "no again",
        fingerprint=second.fingerprint,
        reason_code="other",
    )
    viewed = arrive()

    page = (
        client_of(reader)
        .get(reverse("admin:reststroke_call_refuse", args=[viewed.pk]))
        .content.decode()
    )

    boxes = re.findall(
        r'<div class="reststroke-table-box" role="region" aria-labelledby="([^"]+)" tabindex="0">',
        page,
    )
    assert sorted(boxes) == ["earlier-calls-title", "earlier-refusals-title"]
    assert all(f'<h2 id="{name}">' in page for name in boxes)
