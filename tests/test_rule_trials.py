"""The numbers of a rule on trial, and what each reader gets of them."""

from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from inbox_calls import (
    accepted_by,
    accepted_not_forwarded,
    expired_after_an_acceptance,
    forwarded_by_the_reader,
    refused_at_arrival,
    refused_before_the_forward,
    refused_by_a_rule,
    refused_by_another_person,
)
from inbox_helpers import arrive
from requesters import make_known
from rules import rule_in_force
from tools import allow_decisions, person, search_tool, staff

from reststroke.calls import rule_trials
from reststroke.calls.decisions import decide
from reststroke.calls.rule_trials import TrialCounts, rules_on_trial
from reststroke.models import Call, Decision, Rule, Tool
from reststroke.utils.days import day_of, midnight_of

pytestmark = pytest.mark.django_db

ACCEPT = Rule.Effect.ACCEPT
REFUSE = Rule.Effect.REFUSE
ASK = Rule.Effect.ASK
OBSERVATION = Rule.Mode.OBSERVATION
ON_HIGH = {"argument": "query", "value": "high"}
DAY = timedelta(days=1)


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    return make_known(tool)


@pytest.fixture
def writer(tool):
    """A person who writes the rules of the tool and decides none of its calls."""
    return staff("writer", (), right_on=tool)


def on_trial(tool, effect=REFUSE, **text):
    return rule_in_force(tool, effect, mode=OBSERVATION, **text)


def counts_for(reader, tool):
    """Return the numbers of the one rule on trial of the tool."""
    (trial,) = rules_on_trial(reader, tool)
    return trial.counts


def refused_by(user, call):
    decide(
        call,
        user,
        Decision.Outcome.REFUSED,
        fingerprint=call.fingerprint,
        reason_code="against_policy",
    )
    return call


def waiting(known, tool, decider):
    return arrive()


def accepted_once_of_two(known, tool, decider):
    call = arrive()
    Call.objects.filter(pk=call.pk).update(approvals_needed=2)
    call.refresh_from_db()
    accepted_by(call, decider)
    return call


@pytest.mark.parametrize(
    ("closed", "decided", "opposite"),
    [
        (accepted_not_forwarded, 1, 1),
        (forwarded_by_the_reader, 1, 1),
        (refused_by_another_person, 1, 0),
        (waiting, 0, 0),
        (accepted_once_of_two, 0, 0),
        (refused_by_a_rule, 0, 0),
        (refused_before_the_forward, 0, 0),
        (expired_after_an_acceptance, 0, 0),
    ],
)
def test_only_the_decision_of_a_person_that_closed_the_call_counts(
    tool, known, writer, closed, decided, opposite
):
    on_trial(tool)
    closed(known, tool, person("decider", tool))

    counts = counts_for(writer, tool)

    assert (counts.matched, counts.decided, counts.opposite) == (1, decided, opposite)


@pytest.mark.parametrize(
    ("effect", "text", "approvals", "expected"),
    [
        pytest.param(
            ACCEPT,
            {},
            1,
            {"matched": 1, "decided": 1, "opposite": 1},
            id="accept",
        ),
        pytest.param(
            ACCEPT,
            {},
            2,
            {"waits": 1, "waits_opposite": 1},
            id="accept that still waits",
        ),
        pytest.param(ASK, {}, 1, {"matched": 1, "decided": 1}, id="ask"),
        pytest.param(
            ACCEPT,
            {"argument": "amount", "value": "5"},
            1,
            {"failed": 1},
            id="failed",
        ),
    ],
)
def test_a_refusal_by_a_person_is_the_opposite_of_an_accept_rule_only(
    tool, known, writer, effect, text, approvals, expected
):
    Tool.objects.filter(pk=tool.pk).update(approvals_needed=approvals)
    on_trial(tool, effect, **text)
    refused_by(person("decider", tool), arrive(arguments={"amount": 5}))

    none = dict.fromkeys(
        ("matched", "decided", "opposite", "waits", "waits_opposite", "failed"), 0
    )
    assert counts_for(writer, tool) == TrialCounts(total=1, **{**none, **expected})


def test_a_call_refused_at_the_arrival_is_not_in_the_total(tool, known, writer):
    on_trial(tool)
    arrive()
    refused_at_arrival(known, tool, None)

    assert counts_for(writer, tool).total == 1


def test_the_total_holds_the_calls_of_the_first_day_to_the_last_one(
    tool, known, writer
):
    first = day_of(timezone.now()) + 2 * DAY
    on_trial(tool, start_date=first, end_date=first + DAY)
    second = timedelta(seconds=1)
    start, end = midnight_of(first), midnight_of(first + 2 * DAY)
    for moment in (start - second, start, end - second, end):
        Call.objects.filter(pk=arrive().pk).update(created_at=moment)

    assert counts_for(writer, tool).total == 2


def test_a_person_who_only_decides_finds_nothing_of_a_call_above_their_level(
    tool, known, writer
):
    on_trial(tool)
    rule_in_force(tool, ASK, **ON_HIGH, level=2)
    for query in ("low", "high"):
        arrive(arguments={"query": query})
    reader = person("reader")
    allow_decisions(reader, tool, 1)

    for_reader, for_writer = (counts_for(user, tool) for user in (reader, writer))

    assert (for_reader.total, for_reader.matched) == (1, 1)
    assert (for_writer.total, for_writer.matched) == (2, 2)


def test_a_person_who_neither_decides_nor_writes_the_rules_gets_nothing(tool, known):
    on_trial(tool)
    arrive()
    viewer = staff("viewer", ("view_call", "view_rule"))

    for reader in (viewer, known):
        assert rules_on_trial(reader, tool) == []


def test_too_many_groups_leave_the_numbers_out_for_a_person_who_only_decides(
    tool, known, writer, monkeypatch
):
    monkeypatch.setattr(rule_trials, "_MOST_GROUPS", 1)
    on_trial(tool)
    rule_in_force(tool, ASK, **ON_HIGH, level=2)
    for query in ("a", "high"):
        arrive(arguments={"query": query})
    reader = person("reader", tool)

    assert counts_for(reader, tool) is None
    assert counts_for(writer, tool).total == 2


def test_the_number_of_queries_is_the_same_for_more_calls_and_more_rules(
    tool, known, writer
):
    on_trial(tool)
    decider = person("decider", tool)

    def queries():
        found = []
        for reader in (writer, decider):
            user = type(reader).objects.get(pk=reader.pk)
            with CaptureQueriesContext(connection) as captured:
                rules_on_trial(user, tool)
            found.append(len(captured))
        return found

    accepted_by(arrive(), decider)
    for_one = queries()
    on_trial(tool, ACCEPT)
    for _ in range(3):
        accepted_by(arrive(), decider)

    assert queries() == for_one
