import re
from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from inbox_calls import (
    accepted_by,
    expired_after_an_acceptance,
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
from reststroke.pages.decision_view import EARLIER_CALLS_SHOWN, build_decision_view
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
    call = arrive(known, answer="yes")
    assert forward_call(call.pk)[0].status == CallStatus.FORWARDED
    return call


def forwarded_by_the_reader(known, tool, decider):
    call = arrive(known)
    accepted_by(call, decider)
    assert forward_call(call.pk)[0].status == CallStatus.FORWARDED
    return call


def refused_by_another_person(known, tool, decider):
    call = arrive(known)
    decide(
        call,
        person("other", tool),
        REFUSE,
        "Too late",
        fingerprint=call.compute_fingerprint(),
    )
    return call


def pending_again_after_a_change(known, tool, decider):
    call = arrive(known)
    accepted_by(call, decider)
    waiting_again(call)
    return call


def earlier_calls_of(reader, call):
    response = client_of(reader).get(url("decision", call))
    return response.context["decision_view"].earlier_calls


@pytest.mark.parametrize(
    ("build", "status", "by"),
    [
        (forwarded_by_a_rule, "Transmis", RULE),
        (forwarded_by_the_reader, "Transmis", "decider (vous)"),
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
    viewed = arrive(known)
    earlier = build(known, tool, decider)
    Call.objects.filter(pk=earlier.pk).update(
        created_at=viewed.created_at - timedelta(seconds=1)
    )
    if by is RULE:
        by = f"règle {Rule.objects.get().pk}, version 1"

    [row] = earlier_calls_of(decider, viewed)

    assert (row.status, row.decided_by) == (status, by)


def test_both_pages_list_the_earlier_calls_oldest_first_then_this_call(known, tool):
    reader = staff("reader", ("view_call",))
    allow_decisions(reader, tool)
    first = arrive(known)
    decide(first, person("other", tool), REFUSE, "no", fingerprint=first.fingerprint)
    arrive(known)
    arrive(known, session_reference="session-2")
    viewed = arrive(known)
    arrive(known)

    for page_url in (
        reverse("admin:reststroke_call_refuse", args=[viewed.pk]),
        url("decision", viewed),
    ):
        response = client_of(reader).get(page_url)
        page = response.content.decode()
        sections = page.partition('<ol class="reststroke-sections">')[2].split("<li>")[
            1:
        ]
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


def test_a_row_names_the_requester_only_when_it_differs_from_this_call(known, decider):
    arrive(known)
    Call.objects.update(requester=person("other-requester"))
    arrive(known)

    rows = earlier_calls_of(decider, arrive(known))

    assert [row.requester for row in rows] == ["other-requester", ""]


def test_a_row_of_a_removed_tool_shows_the_names_copied_on_the_call(known, tool):
    arrive(known)
    viewed = arrive(known)
    Tool.objects.filter(pk=tool.pk).delete()
    reader = staff("reader", ("view_call",))

    [row] = build_decision_view(Call.objects.get(pk=viewed.pk), reader).earlier_calls

    assert (row.visible, row.name) == (True, "docs/search")


def test_the_rows_hide_a_call_that_the_reader_may_not_see(known, tool):
    other_tool = reviewed_tool(server="mail", name="send", arguments=tool.arguments)
    reader = person("reader", tool)
    secret = arrive(known)
    decide(
        secret,
        person("refuser-4c1d", tool),
        REFUSE,
        "reason-4c1d",
        fingerprint=secret.compute_fingerprint(),
    )
    # The groups that may decide are listed on the page by design: rename the
    # group of the refuser so that its name does not stand for the person.
    Group.objects.filter(name="refuser-4c1d-group").update(name="deciders")
    Call.objects.filter(pk=secret.pk).update(
        tool=other_tool,
        tool_name="send-4c1d",
        server_name="mail-4c1d",
        requester=person("requester-4c1d"),
        created_at=timezone.now().replace(year=2001, month=2, day=3),
    )

    page = client_of(reader).get(url("decision", arrive(known))).content.decode()

    assert HIDDEN_ROW in page
    for leaked in (
        "send-4c1d",
        "mail-4c1d",
        "requester-4c1d",
        "refuser-4c1d",
        "reason-4c1d",
        "Refusé",
        "2001",
    ):
        assert leaked not in page


def test_a_refusal_of_a_call_that_the_reader_may_not_see_gives_no_earlier_refusal(
    known, tool
):
    hidden = arrive(known)
    decide(
        hidden,
        person("refuser-9e2b", tool),
        REFUSE,
        "reason-9e2b",
        fingerprint=hidden.compute_fingerprint(),
    )
    Tool.objects.filter(pk=tool.pk).delete()
    new_tool = search_tool()
    reader = person("reader", new_tool)

    page = client_of(reader).get(url("decision", arrive(known))).content.decode()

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
    calls = [arrive(known) for _ in range(earlier)]
    Call.objects.filter(pk=calls[0].pk).update(tool_name="oldest-7f3a")

    response = client_of(decider).get(url("decision", arrive(known)))

    page = response.content.decode()
    names = [row.name for row in response.context["decision_view"].earlier_calls]
    assert len(names) == shown
    assert ("docs/oldest-7f3a" in names) is not older_line
    assert (
        "Les appels plus anciens de cette session ne sont pas affichés." in page
    ) is (older_line)


def test_no_earlier_call_says_so(known, decider):
    page = client_of(decider).get(url("decision", arrive(known))).content.decode()

    assert "Aucun appel précédent dans cette session." in page


def test_the_view_makes_no_query_per_earlier_call_or_per_tool(known, tool, decider):
    arrive(known)
    viewed = arrive(known)
    with CaptureQueriesContext(connection) as one:
        build_decision_view(viewed, decider)
    for name in ("one", "two", "three"):
        other = reviewed_tool(server="mail", name=name, arguments=tool.arguments)
        earlier = arrive(known)
        Call.objects.filter(pk=earlier.pk).update(tool=other, tool_name=name)
    viewed = arrive(known)
    with CaptureQueriesContext(connection) as four:
        assert len(build_decision_view(viewed, decider).earlier_calls) == 5

    assert len(four) == len(one)


def test_the_boxes_of_the_earlier_tables_are_named_on_the_inbox_and_the_admin_page(
    known, tool
):
    reader = staff("reader", ("view_call",))
    allow_decisions(reader, tool)
    other = person("other", tool)
    first = arrive(known)
    decide(first, other, REFUSE, "no", fingerprint=first.fingerprint)
    second = arrive(known)
    decide(second, other, REFUSE, "no again", fingerprint=second.fingerprint)
    viewed = arrive(known)

    inbox = client_of(reader).get(url("decision", viewed)).content.decode()
    admin = (
        client_of(reader)
        .get(reverse("admin:reststroke_call_refuse", args=[viewed.pk]))
        .content.decode()
    )

    for page in (inbox, admin):
        boxes = re.findall(
            r'<div class="reststroke-table-box" role="region" aria-labelledby="([^"]+)" tabindex="0">',
            page,
        )
        assert sorted(boxes) == ["earlier-calls-title", "earlier-refusals-title"]
        assert all(f'<h2 id="{name}">' in page for name in boxes)
