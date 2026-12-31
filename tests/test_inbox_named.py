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
    refused_above_the_daily_limit,
    refused_at_arrival,
    refused_before_the_forward,
    refused_with_no_entry_left,
    waiting_again,
)
from inbox_helpers import arrive
from requesters import make_known
from rules import rule_in_force
from tools import client_of, person, search_tool

from reststroke.calls.arrivals import DAILY_LIMIT_REACHED
from reststroke.calls.decisions import decide
from reststroke.calls.expiries import expire_calls
from reststroke.calls.forwards import forward_call
from reststroke.content_emptying import empty_content
from reststroke.models import Agent, Call, CallRight, Decision, Rule
from reststroke.pages.reasons import reason_label
from reststroke.rights import DECLARATION_CHANGED
from reststroke.rules.evaluation import REFUSED_BY_RULE
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

REFUSE = Decision.Outcome.REFUSED
RULE = object()
NONE = ("", "")


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    return make_known(tool, call_right=False)


@pytest.fixture
def decider(tool):
    return person("decider", tool)


def named_response(user, settings=None):
    if settings is not None:
        settings.LANGUAGE_CODE = "en"
    response = client_of(user).get(
        reverse("reststroke_inbox:follow_up_view", args=["mine"])
    )
    assert response.status_code == 200
    return response


def rows_of(response):
    return [
        row
        for group in response.context["groups"]
        for row in group.shown + group.by_rule
    ]


def forwarded_by_a_rule(known, tool, decider):
    group = Group.objects.create(name="callers")
    CallRight.objects.create(tool=tool, group=group)
    known.groups.add(group)
    rule_in_force(tool, Rule.Effect.ACCEPT)
    call = arrive(answer="yes")
    assert forward_call(call.pk)[0].status == CallStatus.FORWARDED
    return call


def refused_by_a_person(known, tool, decider):
    call = arrive()
    decide(
        call,
        decider,
        REFUSE,
        "Too late",
        fingerprint=call.compute_fingerprint(),
        reason_code="other",
    )
    return call


def refused_by_a_rule(known, tool, decider):
    rule_in_force(tool, Rule.Effect.REFUSE)
    return arrive(answer="no")


def pending(known, tool, decider):
    return arrive()


def expired(known, tool, decider):
    call = arrive()
    Call.objects.filter(pk=call.pk).update(deadline=timezone.now() - timedelta(1))
    assert expire_calls() == 1
    return call


def pending_again_after_a_change(known, tool, decider):
    call = arrive()
    accepted_by(call, decider)
    waiting_again(call)
    return call


@pytest.mark.parametrize(
    ("build", "expected"),
    [
        (forwarded_by_a_rule, (RULE, "")),
        (refused_by_a_person, ("decider", "Autre\nToo late")),
        (refused_by_a_rule, (RULE, reason_label(REFUSED_BY_RULE))),
        (refused_at_arrival, ("", "Non permis, voir l’audit")),
        (refused_with_no_entry_left, NONE),
        (refused_above_the_daily_limit, ("", reason_label(DAILY_LIMIT_REACHED))),
        (pending, NONE),
        (expired, NONE),
        (refused_before_the_forward, ("", reason_label(DECLARATION_CHANGED))),
        (expired_after_an_acceptance, NONE),
        (pending_again_after_a_change, NONE),
    ],
    ids=lambda case: getattr(case, "__name__", None),
)
def test_decided_by_and_the_reason_are_right_for_each_way_a_call_can_end(
    known, tool, decider, build, expected
):
    call = build(known, tool, decider)
    by, reason = expected

    (row,) = rows_of(named_response(known))

    if by is RULE:
        by = "une règle"
    assert row.call.pk == call.pk
    assert (row.by, row.reason) == (by, reason)


@pytest.mark.parametrize("calls", [1, 0])
def test_the_page_shows_the_empty_text_only_when_no_call_names_the_reader(
    known, settings, calls
):
    settings.LANGUAGE_CODE = "en"
    for _ in range(calls):
        arrive()

    page = (
        client_of(known)
        .get(reverse("reststroke_inbox:follow_up_view", args=["mine"]))
        .content.decode()
    )

    assert ("No call names you as the requester." in page) is (calls == 0)


def test_the_page_lists_the_calls_of_the_reader_newest_first(known, decider):
    other = person("other")
    Agent.objects.get().requesters.add(other)
    older, newer = arrive(), arrive()
    arrive(requester="other")

    rows = rows_of(named_response(known))

    assert [row.call.pk for row in rows] == [newer.pk, older.pk]


def test_a_reason_shows_in_its_visible_form(known, decider, settings):
    refused = arrive()
    decide(
        refused,
        decider,
        REFUSE,
        "no" + chr(0x202E) + "way\nAccepted",
        fingerprint=refused.compute_fingerprint(),
        reason_code="other",
    )

    response = named_response(known, settings)

    [row] = rows_of(response)
    assert row.reason == "Other\nno\\u202eway\\u000aAccepted"
    assert chr(0x202E) not in response.content.decode()
    assert 'no<span class="reststroke-escape">\\u202e</span>way' in (
        response.content.decode()
    )


def accepted_by_a_person(known, tool, decider):
    call = arrive()
    accepted_by(call, decider)
    return call


def refused_by_a_person_then_emptied(known, tool, decider):
    call = refused_by_a_person(known, tool, decider)
    empty_content(0, now=timezone.now() + timedelta(days=2))
    return call


@pytest.mark.parametrize(
    ("build", "shown"),
    [
        (refused_by_a_person, True),
        (refused_by_a_person_then_emptied, False),
        (refused_by_a_rule, False),
        (refused_at_arrival, False),
        (accepted_by_a_person, False),
    ],
    ids=lambda case: getattr(case, "__name__", None),
)
def test_only_the_refusal_by_a_person_says_how_to_have_the_call_made_again(
    known, tool, decider, settings, build, shown
):
    build(known, tool, decider)

    page = named_response(known, settings).content.decode()

    assert ("Refused by mistake? Ask the agent" in page) is shown


def test_a_requester_who_may_not_decide_gets_no_link_to_the_decision_page(
    known, decider
):
    call = arrive()

    page = named_response(known).content.decode()

    assert f"calls/{call.pk}" not in page
    assert "<a href" not in page.split("<tbody")[1]


def test_the_tab_shows_to_every_person_and_the_view_is_the_current_entry(
    known, settings
):
    page = named_response(known, settings).content.decode()

    assert re.search(
        rf'<a class="reststroke-tab" href="{reverse("reststroke_inbox:follow_up")}"'
        r' aria-current="page">Follow-up</a>',
        page,
    )
    assert re.search(r'<a href="[^"]*" aria-current="page">In my name', page)
    assert "To decide" not in page


def test_a_person_who_may_decide_no_tool_goes_to_this_page_from_the_list(known):
    list_url = reverse("reststroke_inbox:list")

    response = client_of(known).get(list_url)

    assert response.status_code == 302
    assert response.url == reverse("reststroke_inbox:follow_up")


def test_the_number_of_queries_does_not_grow_with_the_number_of_rows(known, decider):
    def count():
        client = client_of(known)
        with CaptureQueriesContext(connection) as queries:
            client.get(reverse("reststroke_inbox:follow_up_view", args=["mine"]))
        return len(queries)

    def add_four_calls():
        arrive()
        call = arrive()
        decide(
            call,
            decider,
            REFUSE,
            "reason",
            fingerprint=call.compute_fingerprint(),
            reason_code="other",
        )
        refused_above_the_daily_limit(known, None, decider)

    refused_at_arrival(known, None, decider)
    Agent.objects.get().requesters.set([known])
    Agent.objects.update(contact=Group.objects.create(name="support"))
    add_four_calls()
    one = count()
    for _ in range(2):
        add_four_calls()

    assert count() == one


def test_each_row_shows_the_message_of_the_requester_in_its_visible_form(
    known, decider, settings
):
    with_message, without = arrive(), arrive()
    Call.objects.filter(pk=with_message.pk).update(
        requester_message="first" + chr(0x202E) + "line\nsecond line"
    )
    Call.objects.filter(pk=without.pk).update(requester_message="")

    page = named_response(known, settings).content.decode()

    assert chr(0x202E) not in page
    assert (
        'first<span class="reststroke-escape">\\u202e</span>line<br>second line' in page
    )
    assert page.count('class="reststroke-passed-text"') == 1


def test_only_a_call_that_waits_shows_the_time_left_or_that_its_deadline_passed(
    known, decider, settings
):
    waiting, late, closed = arrive(), arrive(), arrive()
    now = timezone.now()
    Call.objects.filter(pk=waiting.pk).update(
        deadline=now + timedelta(hours=5, minutes=30)
    )
    Call.objects.filter(pk=late.pk).update(deadline=now - timedelta(hours=1))
    Call.objects.filter(pk=closed.pk).update(
        deadline=now + timedelta(hours=5, minutes=30)
    )
    closed.refresh_from_db()
    decide(
        closed,
        decider,
        REFUSE,
        "no",
        fingerprint=closed.compute_fingerprint(),
        reason_code="other",
    )
    page = named_response(known, settings).content.decode()
    cells = {
        pk: re.search(rf"<td[^>]*>{pk}</td>(.*?)</tr>", page, re.DOTALL).group(1)
        for pk in (waiting.pk, late.pk, closed.pk)
    }

    assert "5\xa0hours" in cells[waiting.pk]
    assert " left" in cells[waiting.pk]
    assert "deadline passed" in cells[late.pk]
    assert " left" not in cells[closed.pk]
    assert "deadline passed" not in cells[closed.pk]
