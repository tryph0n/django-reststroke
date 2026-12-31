"""The numbers and the calls of a rule on trial, and what each reader gets of them."""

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
from rules import propose_and_activate, rule_in_force, two_authors, waiting_rule
from tools import allow_decisions, person, search_tool, staff

from reststroke.audit_purge import purge_audit
from reststroke.calls import rule_trials
from reststroke.calls.decisions import decide
from reststroke.calls.rule_trials import (
    TrialCounts,
    TrialNumbers,
    read_trial,
    rules_on_trial,
)
from reststroke.models import Call, Decision, Rule, RuleRight, RuleVersion, Tool
from reststroke.models.base import _allow_purge
from reststroke.pages.trial_lines import trial_lines
from reststroke.rules.personal import make_personal_rule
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


def read(reader, version, page=1, per_page=50):
    return read_trial(reader, version.pk, page=page, per_page=per_page)


def calls_of(trial):
    return [row.call for row in trial.page]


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
    rule = on_trial(tool)
    call = closed(known, tool, person("decider", tool))

    trial = read(writer, rule.in_force)

    counts = trial.counts
    assert (counts.matched, counts.decided, counts.opposite) == (1, decided, opposite)
    assert [(row.call, row.opposite) for row in trial.page] == [(call, opposite == 1)]


@pytest.mark.parametrize(
    ("effect", "text", "approvals", "expected", "opposite"),
    [
        pytest.param(
            ACCEPT,
            {},
            1,
            {"matched": 1, "decided": 1, "opposite": 1},
            True,
            id="accept",
        ),
        pytest.param(
            ACCEPT,
            {},
            2,
            {"waits": 1, "waits_opposite": 1},
            True,
            id="accept that still waits",
        ),
        pytest.param(ASK, {}, 1, {"matched": 1, "decided": 1}, False, id="ask"),
        pytest.param(
            ACCEPT,
            {"argument": "amount", "value": "5"},
            1,
            {"failed": 1},
            False,
            id="failed",
        ),
    ],
)
def test_a_refusal_by_a_person_is_the_opposite_of_an_accept_rule_only(
    tool, known, writer, effect, text, approvals, expected, opposite
):
    Tool.objects.filter(pk=tool.pk).update(approvals_needed=approvals)
    rule = on_trial(tool, effect, **text)
    refused_by(person("decider", tool), arrive(arguments={"amount": 5}))

    trial = read(writer, rule.in_force)

    none = dict.fromkeys(
        ("matched", "decided", "opposite", "waits", "waits_opposite", "failed"), 0
    )
    assert trial.counts == TrialCounts(total=1, **{**none, **expected})
    assert [row.opposite for row in trial.page] == [opposite]


def test_each_version_has_the_calls_that_arrived_during_its_own_trial(
    tool, known, writer
):
    people = two_authors()
    rule = waiting_rule(tool, people[0])
    arrive()
    propose_and_activate(rule, people, REFUSE, mode=OBSERVATION)
    first = arrive()
    propose_and_activate(rule, people, REFUSE, mode=OBSERVATION, **ON_HIGH)
    second = [arrive(arguments={"query": query}) for query in ("high", "low")]
    propose_and_activate(rule, people, ASK)
    arrive()
    one, two, three = RuleVersion.objects.filter(rule=str(rule.pk)).order_by("number")

    trials = [read(writer, version) for version in (one, two)]

    assert [calls_of(trial) for trial in trials] == [[first], [second[0]]]
    assert [trial.counts.total for trial in trials] == [1, 2]
    assert [trial.counts.matched for trial in trials] == [1, 1]
    assert [trial.ended for trial in trials] == [True, True]
    assert read(writer, three) is None
    assert rules_on_trial(writer, tool) == []


def test_a_call_refused_at_the_arrival_is_not_in_the_total(tool, known, writer):
    rule = on_trial(tool)
    arrive()
    refused_at_arrival(known, tool, None)

    assert read(writer, rule.in_force).counts.total == 1
    assert rules_on_trial(writer, tool)[0].numbers.total == 1


def test_the_total_holds_the_calls_of_the_first_day_to_the_last_one(
    tool, known, writer
):
    first = day_of(timezone.now()) + 2 * DAY
    rule = on_trial(tool, start_date=first, end_date=first + DAY)
    second = timedelta(seconds=1)
    start, end = midnight_of(first), midnight_of(first + 2 * DAY)
    for moment in (start - second, start, end - second, end):
        Call.objects.filter(pk=arrive().pk).update(created_at=moment)

    assert read(writer, rule.in_force).counts.total == 2


def test_a_deleted_rule_keeps_its_numbers_and_its_calls_until_its_removal(
    tool, known, writer
):
    version = on_trial(tool).in_force
    call = arrive()
    Rule.objects.get().delete()
    arrive()

    trial = read(writer, version)

    assert (trial.counts.total, trial.counts.matched) == (1, 1)
    assert (calls_of(trial), trial.personal, trial.tool) == ([call], False, tool)


def test_a_rule_deleted_with_no_record_has_no_total_and_an_unknown_scope(
    tool, known, writer
):
    version = on_trial(tool).in_force
    call = arrive()
    with connection.cursor() as cursor:
        cursor.execute("DELETE FROM reststroke_rule")

    trial = read(writer, version)

    assert (trial.counts.total, trial.counts.matched) == (None, 1)
    assert (calls_of(trial), trial.personal) == ([call], None)


@pytest.mark.parametrize("deleted", [False, True])
def test_a_trial_has_no_total_when_the_version_that_ended_it_was_purged(
    tool, known, writer, deleted
):
    people = two_authors()
    rule = waiting_rule(tool, people[0])
    propose_and_activate(rule, people, REFUSE, mode=OBSERVATION)
    arrive()
    propose_and_activate(rule, people, ASK)
    arrive()
    if deleted:
        Rule.objects.get().delete()
    else:
        propose_and_activate(rule, people, ACCEPT)
    one, two = RuleVersion.objects.filter(rule=str(rule.pk)).order_by("number")[:2]
    assert read(writer, one).counts.total == 1

    with _allow_purge():
        RuleVersion.objects.filter(pk=two.pk).delete()

    counts = read(writer, one).counts
    assert (counts.total, counts.matched) == (None, 1)


def test_a_deleted_rule_is_found_by_its_calls_after_a_new_name_of_the_tool(
    tool, known, writer
):
    version = on_trial(tool).in_force
    call = arrive()
    Rule.objects.get().delete()
    Tool.objects.filter(pk=tool.pk).update(name="renamed")

    for reader in (writer, person("decider", tool)):
        assert calls_of(read(reader, version)) == [call]


@pytest.mark.parametrize("hidden", ["alice", "bob"])
def test_an_ended_trial_with_no_call_that_opens_is_not_found_whatever_was_hidden(
    tool, known, hidden
):
    """The purge keeps version 2 only when a call cites it, so for "bob" only."""
    people = two_authors()
    above_100 = {"comparison": Rule.Comparison.AT_LEAST, "lower_bound": 100}
    rule_in_force(tool, ASK, argument="amount", level=2, **above_100)
    rule = waiting_rule(tool, people[0])
    on_bob = {"mode": OBSERVATION, "argument": "query", "value": "bob"}
    propose_and_activate(rule, people, REFUSE, **on_bob)
    opened = arrive(arguments={"query": "bob", "amount": 1})
    propose_and_activate(rule, people, REFUSE, **on_bob)
    arrive(arguments={"query": hidden, "amount": 100})
    propose_and_activate(rule, people, REFUSE, **on_bob)
    versions = list(RuleVersion.objects.filter(rule=str(rule.pk)).order_by("number"))
    reader = person("reader", tool)

    def found():
        trials = [read(reader, version) for version in versions]
        return [trial and calls_of(trial) for trial in trials]

    assert found() == [[opened], None, []]
    purge_audit(0, now=timezone.now() + DAY)
    assert found() == [[opened], None, []]
    Rule.objects.get(pk=rule.pk).delete()
    assert found() == [[opened], None, None]


def test_a_personal_rule_is_told_apart_also_after_its_removal(tool, known, writer):
    rule = make_personal_rule(known, tool)
    propose_and_activate(rule, two_authors(), ACCEPT, mode=OBSERVATION)
    version = RuleVersion.objects.get(rule=str(rule.pk))

    assert [trial.personal for trial in rules_on_trial(writer, tool)] == [True]
    assert read(writer, version).personal is True
    Rule.objects.get().delete()
    assert read(writer, version).personal is True


def test_a_tool_created_again_under_the_same_names_does_not_get_the_old_trial(
    tool, known, writer
):
    version = on_trial(tool).in_force
    Tool.objects.get().delete()
    again = search_tool()
    RuleRight.objects.create(tool=again, group=writer.groups.get())

    assert read(writer, version) is None


def test_a_person_who_only_decides_finds_nothing_of_a_call_above_their_level(
    tool, known, writer
):
    rule = on_trial(tool)
    rule_in_force(tool, ASK, **ON_HIGH, level=2)
    low, high = (arrive(arguments={"query": query}) for query in ("low", "high"))
    reader = person("reader")
    allow_decisions(reader, tool, 1)

    trial, for_writer = (read(user, rule.in_force) for user in (reader, writer))

    assert (trial.counts.total, trial.counts.matched) == (1, 1)
    assert [(row.call, row.may_open) for row in trial.page] == [(low, True)]
    assert trial.only_open_calls
    assert (for_writer.counts.total, for_writer.counts.matched) == (2, 2)
    assert [(row.call, row.may_open) for row in for_writer.page] == [
        (high, False),
        (low, False),
    ]
    assert not for_writer.only_open_calls
    for user, one in ((reader, trial), (writer, for_writer)):
        assert [found.numbers for found in rules_on_trial(user, tool)] == [
            TrialNumbers(one.counts.total, one.counts.matched)
        ]


def test_a_person_who_neither_decides_nor_writes_the_rules_gets_nothing(tool, known):
    rule = on_trial(tool)
    arrive()
    viewer = staff("viewer", ("view_call", "view_rule"))

    for reader in (viewer, known):
        assert read(reader, rule.in_force) is None
        assert rules_on_trial(reader, tool) == []


def test_the_calls_with_the_opposite_come_first_then_the_newest(tool, known, writer):
    rule = on_trial(tool)
    decider = person("decider", tool)
    calls = [arrive() for _ in range(5)]
    for index in (0, 2):
        accepted_by(calls[index], decider)

    pages = [read(writer, rule.in_force, page=n, per_page=3) for n in ("1", "2", "9")]

    assert [[calls.index(call) for call in calls_of(page)] for page in pages] == [
        [2, 0, 4],
        [3, 1],
        [3, 1],
    ]


@pytest.mark.parametrize("hidden", ["alice", "bob"])
def test_too_many_groups_leave_the_numbers_out_and_a_hidden_match_tells_nothing(
    tool, known, writer, monkeypatch, hidden
):
    """The hidden call takes one of the three places, also when the rule reads it."""
    monkeypatch.setattr(rule_trials, "_MOST_GROUPS", 1)
    monkeypatch.setattr(rule_trials, "NEWEST_READ", 3)
    rule = on_trial(tool, argument="query", value="bob")
    rule_in_force(
        tool,
        ASK,
        argument="amount",
        comparison=Rule.Comparison.AT_LEAST,
        lower_bound=100,
        level=2,
    )
    calls = [arrive(arguments={"query": "bob", "amount": n}) for n in (1, 2, 3)]
    arrive(arguments={"query": hidden, "amount": 100})
    reader = person("reader", tool)

    trial = read(reader, rule.in_force)

    assert (trial.counts, calls_of(trial)) == (None, [calls[2], calls[1]])
    assert [found.numbers for found in rules_on_trial(reader, tool)] == [None]
    assert read(writer, rule.in_force).counts.total == 4


def test_the_number_of_queries_is_the_same_for_more_calls_and_more_rules(
    tool, known, writer
):
    version = on_trial(tool).in_force
    decider = person("decider", tool)
    readers = [writer, decider]

    def queries():
        found = []
        for reader in readers:
            for ask in (
                lambda user: read(user, version),
                lambda user: trial_lines(user, tool),
            ):
                user = type(reader).objects.get(pk=reader.pk)
                with CaptureQueriesContext(connection) as captured:
                    ask(user)
                found.append(len(captured))
        return found

    accepted_by(arrive(), decider)
    for_one = queries()
    on_trial(tool, ACCEPT)
    for _ in range(3):
        accepted_by(arrive(), decider)

    assert queries() == for_one
