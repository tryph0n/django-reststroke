from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from inbox_calls import accepted_by
from inbox_helpers import arrive, url
from requesters import make_known
from tools import allow_decisions, client_of, search_tool, staff

from reststroke.calls.decisions import approved_by
from reststroke.models import Call
from reststroke.pages.decision_view import build_decision_view
from reststroke.pages.inbox import decidable_calls

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def english(settings):
    settings.LANGUAGE_CODE = "en"


@pytest.fixture
def tool():
    return search_tool()


def decider(name, tool):
    user = staff(name, ("view_call",))
    allow_decisions(user, tool)
    return user


@pytest.fixture
def first(tool):
    return decider("first", tool)


@pytest.fixture
def second(tool):
    return decider("second", tool)


@pytest.fixture
def call(tool, first, second):
    make_known(tool, call_right=False)
    return arrive_needing(2)


def arrive_needing(approvals):
    created = arrive()
    Call.objects.filter(pk=created.pk).update(approvals_needed=approvals)
    created.refresh_from_db()
    return created


def page_of(user, call):
    response = client_of(user).get(url("decision", call))
    assert response.status_code == 200
    return response.content.decode()


def listed_for(user):
    return [listed.pk for listed in decidable_calls(user)]


def test_after_the_first_acceptance_the_inbox_hides_the_accept_from_that_person_only(
    call, first, second
):
    other = arrive_needing(2)
    accepted_by(call, first)

    assert listed_for(first) == [other.pk]
    assert listed_for(second) == [call.pk, other.pk]

    mine = page_of(first, call)
    assert "Approvals: 1 of 2" in mine
    assert "Accepted by: first (you)" in mine
    assert url("accept", call) not in mine
    assert url("refuse", call) in mine
    assert "You accepted" in mine
    assert "one approval is missing" in mine
    assert "You decide" not in mine

    theirs = page_of(second, call)
    assert "Approvals: 1 of 2" in theirs
    assert "Accepted by: first" in theirs
    assert url("accept", call) in theirs


def test_a_call_that_needs_one_approval_shows_no_approvals(tool, first):
    make_known(tool, call_right=False)

    assert "Approvals" not in page_of(first, arrive())


def test_the_list_keeps_a_call_for_a_person_whose_acceptance_is_of_an_earlier_version(
    call, first
):
    accepted_by(call, first)
    Call.objects.filter(pk=call.pk).update(requester_message="changed")

    assert listed_for(first) == [call.pk]


def test_the_accepted_call_names_each_person_who_accepted(call, first, second):
    accepted_by(call, first)
    accepted_by(call, second)
    call.refresh_from_db()
    assert call.status == "accepted"

    on_the_page = client_of(second).get(url("decision", call))
    assert "by first and second (you), " in on_the_page.content.decode()

    mine = client_of(call.requester).get(
        reverse("reststroke_inbox:follow_up_view", args=["mine"])
    )
    assert [row.by for group in mine.context["groups"] for row in group.shown] == [
        "first, second"
    ]


def test_an_earlier_call_of_the_session_names_each_person_who_accepted(
    call, first, second
):
    accepted_by(call, first)
    accepted_by(call, second)
    viewed = arrive()
    Call.objects.filter(pk=call.pk).update(
        created_at=viewed.created_at - timedelta(seconds=1)
    )

    [row] = build_decision_view(viewed, first).earlier_calls

    assert row.decided_by == "first (you), second"


def test_the_approved_calls_are_read_with_queries_that_do_not_grow_with_the_calls(
    call, first
):
    accepted_by(call, first)

    def read(calls):
        with CaptureQueriesContext(connection) as queries:
            held = approved_by(first, calls)
        return held, len(queries), sum(len(q["sql"]) for q in queries)

    one = read([call])
    many_calls = [call, *(arrive_needing(2) for _ in range(5))]
    many = read(many_calls)

    assert one[0] == many[0] == {call.pk}
    assert many[1] == one[1]
    assert many[2] < one[2] * 2
