"""The page of the inbox when no call waits, with what the person decided today."""

from datetime import UTC, datetime, timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone, translation
from inbox_calls import accepted_by, forwarded_by_the_reader
from inbox_helpers import arrive, url
from requesters import make_known
from rules import rule_in_force
from tools import allow_decisions, client_of, person, search_tool

from reststroke.calls.decisions import decide
from reststroke.calls.outcomes import report_outcome
from reststroke.models import Call, Decision, Rule
from reststroke.pages.decided_today import decided_today

pytestmark = pytest.mark.django_db

LIST = reverse("reststroke_inbox:list")


@pytest.fixture(autouse=True)
def _english(settings):
    settings.LANGUAGE_CODE = "en"


@pytest.fixture
def tool():
    tool = search_tool()
    tool.what_it_does, tool.main_argument = "Searches the docs.", "query"
    tool.save()
    return tool


@pytest.fixture
def known(tool):
    return make_known(tool, call_right=False)


@pytest.fixture
def decider(tool):
    return person("decider", tool)


def refuse(call, user, details="Too late"):
    decide(
        call,
        user,
        Decision.Outcome.REFUSED,
        details,
        fingerprint=call.compute_fingerprint(),
        reason_code="other",
    )


def decided_at(call, moment):
    Decision.objects.filter(call=call).update(decided_at=moment)


def test_with_no_call_left_the_page_says_so_and_shows_no_table_before_a_decision(
    known, decider
):
    response = client_of(decider).get(LIST)

    page = response.content.decode()
    assert "All done." in page
    assert (
        "No call waits for your decision. "
        "The next one will be in the list “To decide”." in page
    )
    assert reverse("reststroke_inbox:notifications") in page
    assert response.context["decided"] == []
    assert "Your decisions today" not in page


def test_with_no_call_left_the_page_shows_what_the_person_decided_and_what_the_tool_did(
    known, tool, decider
):
    failed = forwarded_by_the_reader(known, tool, decider)
    report_outcome(failed.pk, Call.Outcome.FAILED)
    refused = arrive()
    refuse(refused, decider, "Ask" + chr(0x202E) + "again")

    response = client_of(decider).get(LIST)

    rows = [
        (row.action, row.value, row.decision, row.reason, row.details, row.tool)
        for row in response.context["decided"]
    ]
    action, value = "Searches the docs", ("query", "arguments-7f3a", "")
    assert rows == [
        (action, value, "Refused", "Other", "Ask\\u202eagain", "Nothing went out"),
        (action, value, "Accepted", "", "", "Failed"),
    ]
    page = response.content.decode()
    assert "Your decisions today" in page
    assert url("decision", failed) in page
    assert url("decision", refused) in page


def test_a_waiting_call_leaves_no_place_for_the_decisions_of_the_day(
    known, tool, decider
):
    refuse(arrive(), decider)
    arrive()

    page = client_of(decider).get(LIST).content.decode()

    assert "All done." not in page
    assert "Your decisions today" not in page


def test_only_the_decisions_of_the_person_since_midnight_of_the_shown_zone_are_there(
    known, tool, decider, monkeypatch
):
    midnight, before, theirs = arrive(), arrive(), arrive()
    refuse(midnight, decider)
    refuse(before, decider)
    refuse(theirs, person("other", tool))
    # Midnight of 2 July in Kiritimati, 14 hours ahead of UTC.
    start = datetime(2026, 7, 1, 10, tzinfo=UTC)
    decided_at(midnight, start)
    decided_at(theirs, start)
    decided_at(before, start - timedelta(seconds=1))
    monkeypatch.setattr(timezone, "now", lambda: start + timedelta(hours=1))

    with timezone.override("Pacific/Kiritimati"):
        assert [row.url for row in decided_today(decider)] == [
            url("decision", midnight)
        ]


def test_a_call_that_the_person_accepted_then_refused_shows_once_as_refused(
    known, tool, decider
):
    call = arrive()
    Call.objects.filter(pk=call.pk).update(approvals_needed=2)
    accepted_by(call, decider)
    refuse(Call.objects.get(pk=call.pk), decider)

    with translation.override("en"):
        assert [row.decision for row in decided_today(decider)] == ["Refused"]


def test_a_call_above_the_level_of_the_person_now_shows_no_value_reason_or_link(
    known, tool, decider
):
    call = arrive()
    refuse(call, decider, "not for arguments-7f3a")
    rule_in_force(tool, Rule.Effect.ASK, level=1)

    response = client_of(decider).get(LIST)

    [row] = response.context["decided"]
    said = (row.action, row.decision, row.tool)
    assert said == ("docs/search", "Refused", "Nothing went out")
    page = response.content.decode()
    assert "arguments-7f3a" not in page
    assert url("decision", call) not in page
    assert client_of(decider).get(url("decision", call)).status_code == 404


def test_a_call_in_the_name_of_a_person_who_lost_its_right_still_opens(known, tool):
    call = arrive()
    Call.objects.filter(pk=call.pk).update(rights_class=Call.RightsClass.WITHIN)
    allow_decisions(known, tool)
    refuse(Call.objects.get(pk=call.pk), known)
    rule_in_force(tool, Rule.Effect.ASK, level=1)

    [row] = decided_today(known)

    assert row.url == url("decision", call)


def test_the_number_of_queries_does_not_grow_with_the_number_of_decisions(
    known, tool, decider
):
    def count():
        client = client_of(decider)
        with CaptureQueriesContext(connection) as queries:
            client.get(LIST)
        return len(queries)

    refuse(arrive(), decider)
    one = count()
    for _ in range(3):
        refuse(arrive(), decider)
        forwarded_by_the_reader(known, tool, decider)

    assert count() == one
