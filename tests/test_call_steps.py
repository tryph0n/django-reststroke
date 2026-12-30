from datetime import UTC, datetime, timedelta

import pytest
from django.db.models import QuerySet
from django.utils import timezone, translation
from inbox_calls import (
    accepted_by,
    accepted_not_forwarded,
    expired_after_an_acceptance,
    forwarded_by_the_reader,
    refused_at_arrival,
    refused_before_the_forward,
    refused_by_a_rule,
    refused_by_another_person,
    refused_with_no_entry_left,
)
from inbox_helpers import arrive
from requesters import make_known
from rules import rule_in_force
from tools import person, search_tool

from reststroke.agent_entries import stop_agent
from reststroke.calls.forwards import forward_call
from reststroke.calls.outcomes import report_outcome
from reststroke.content_emptying import empty_content
from reststroke.models import Agent, AuditEntry, Call, Decision, Rule
from reststroke.models.base import _allow_purge
from reststroke.pages.call_steps import call_steps, tool_text
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

DECIDED = datetime(2026, 7, 1, 10, 5, tzinfo=UTC)
REFUSED = datetime(2026, 7, 1, 10, 6, tzinfo=UTC)
LEFT = datetime(2026, 7, 1, 10, 7, tzinfo=UTC)
REPORTED = datetime(2026, 7, 1, 10, 8, tzinfo=UTC)


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    return make_known(tool)


@pytest.fixture
def decider(tool):
    return person("decider", tool)


def steps_of(call, reader):
    """Return the steps of the call in English, with one known time for each event."""
    Decision.objects.filter(call=call).update(decided_at=DECIDED)
    # The audit refuses each change through its own queryset.
    entries = QuerySet(AuditEntry).filter(call=call)
    entries.filter(new_status=CallStatus.REFUSED).update(created_at=REFUSED)
    gone = entries.filter(new_status=CallStatus.FORWARDED)
    gone.filter(old_status=CallStatus.ACCEPTED).update(created_at=LEFT)
    gone.filter(old_status=CallStatus.FORWARDED).update(created_at=REPORTED)
    with translation.override("en"), timezone.override(UTC):
        return call_steps(Call.objects.get(pk=call.pk), reader)


def told(step):
    """Return what a step shows: its mark, its panel, its title and its sentences."""
    mark = step.mark.removeprefix("reststroke-is-")
    return [mark, step.pin, step.title, *step.lines, *step.advice]


def accepted_by_a_rule(known, tool, decider):
    rule_in_force(tool, Rule.Effect.ACCEPT, pk=12)
    return arrive(answer="yes")


def accepted_by_a_rule_and_gone(known, tool, decider):
    call = accepted_by_a_rule(known, tool, decider)
    assert forward_call(call.pk)[0].status == CallStatus.FORWARDED
    return call


def accepted_by_a_rule_then_refused(known, tool, decider):
    call = accepted_by_a_rule(known, tool, decider)
    stop_agent(Agent.objects.get(), decider)
    return call


def accepted_and_late(known, tool, decider):
    call = accepted_not_forwarded(known, tool, decider)
    Call.objects.filter(pk=call.pk).update(
        deadline=timezone.now() - timedelta(seconds=1)
    )
    return call


def refused_while_it_waited(known, tool, decider):
    """Refuse a call that one of two persons had accepted: nobody decided it."""
    call = arrive()
    Call.objects.filter(pk=call.pk).update(approvals_needed=2)
    accepted_by(call, decider)
    stop_agent(Agent.objects.get(), decider)
    return call


def reported(outcome):
    def build(known, tool, decider):
        call = forwarded_by_the_reader(known, tool, decider)
        report_outcome(call.pk, outcome)
        return call

    return build


HERE = "The call is here"
STOPPED = "The call stopped here"
BY_PERSON = "by decider (you), July 1, 2026, 10:05 a.m."
BY_RULE = "by rule 12, version 1, July 1, 2026, 10:05 a.m."
ACCEPTED_STEP = ["on", "", "Accepted", BY_PERSON]
GONE = ["Gone to the tool", "on July 1, 2026, 10:07 a.m."]
NOT_GONE = ["never", "", "Nothing went out"]
NO_RESULT = ["never", "", "No result"]


@pytest.mark.parametrize(
    ("build", "line", "goes", "decision", "tool_step", "result"),
    [
        pytest.param(
            accepted_not_forwarded,
            "Accepted, not gone out yet",
            "What goes out",
            [
                *("now", HERE, "Accepted", BY_PERSON),
                "The call waits for the agent to come and get the answer.",
            ],
            ["next", "", "Not gone out yet"],
            ["next", "", "The result", "Shown here, if it is reported."],
            id="accepted by a person",
        ),
        pytest.param(
            accepted_by_a_rule,
            "Accepted, not gone out yet",
            "What goes out",
            [
                *("now", HERE, "Accepted", BY_RULE),
                (
                    "It should have gone out at once. If it is still here in a "
                    "minute, it will probably not go out any more."
                ),
            ],
            ["next", "", "Not gone out yet"],
            ["next", "", "No result"],
            id="accepted by a rule",
        ),
        pytest.param(
            forwarded_by_the_reader,
            "Accepted, waiting for the result",
            "What went out",
            ACCEPTED_STEP,
            ["now", HERE, *GONE],
            ["next", "", "Result not known yet"],
            id="gone with no result yet",
        ),
        pytest.param(
            accepted_by_a_rule_and_gone,
            "Accepted, waiting for the result",
            "What went out",
            ["on", "", "Accepted", BY_RULE],
            ["now", HERE, *GONE],
            ["next", "", "Result not known yet"],
            id="accepted by a rule and gone",
        ),
        pytest.param(
            reported("unknown"),
            "Accepted, unknown result",
            "What went out",
            ACCEPTED_STEP,
            ["on", "Last known step", *GONE],
            [
                *("next", "", "Unknown result", "The tool may have acted."),
                "Check in the tool before you accept a call that repeats this one.",
            ],
            id="unknown result",
        ),
        pytest.param(
            reported("succeeded"),
            "Accepted, the tool succeeded",
            "What went out",
            ACCEPTED_STEP,
            ["on", "", *GONE],
            ["on", "Finished", "Succeeded", "reported July 1, 2026, 10:08 a.m."],
            id="succeeded",
        ),
        pytest.param(
            reported("failed"),
            "Accepted, the tool failed",
            "What went out",
            ACCEPTED_STEP,
            ["on", "", *GONE],
            [
                *("stop", STOPPED, "Failed", "reported July 1, 2026, 10:08 a.m."),
                "Check in the tool what was done.",
                "reststroke never sends a call again.",
            ],
            id="failed",
        ),
        pytest.param(
            refused_by_another_person,
            "Refused, nothing went out",
            "What did not go out",
            [
                *("stop", STOPPED, "Refused", "by other, July 1, 2026, 10:05 a.m."),
                (
                    "Refused by mistake? Ask requester to have the agent make the "
                    "call again."
                ),
            ],
            NOT_GONE,
            NO_RESULT,
            id="refused by a person",
        ),
        pytest.param(
            refused_by_a_rule,
            "Refused, nothing went out",
            "What did not go out",
            ["stop", STOPPED, "Refused", BY_RULE],
            NOT_GONE,
            NO_RESULT,
            id="refused by a rule",
        ),
        pytest.param(
            refused_at_arrival,
            "Refused, nothing went out",
            "What did not go out",
            [
                *("stop", STOPPED, "Refused"),
                "by reststroke, on arrival, July 1, 2026, 10:06 a.m.",
                "Not allowed, see the audit.",
            ],
            NOT_GONE,
            NO_RESULT,
            id="refused at its arrival",
        ),
        pytest.param(
            refused_while_it_waited,
            "Refused, nothing went out",
            "What did not go out",
            [
                *("stop", STOPPED, "Refused"),
                "by reststroke, while it waited, July 1, 2026, 10:06 a.m.",
                "The agent is disabled.",
            ],
            NOT_GONE,
            NO_RESULT,
            id="refused while it waited",
        ),
        pytest.param(
            refused_with_no_entry_left,
            "Refused, nothing went out",
            "What did not go out",
            ["stop", STOPPED, "Refused", "by reststroke"],
            NOT_GONE,
            NO_RESULT,
            id="refused with no audit entry left",
        ),
        pytest.param(
            accepted_and_late,
            "Accepted, never went out",
            "What did not go out",
            ACCEPTED_STEP,
            [
                *("stop", STOPPED, "Never went out"),
                "The deadline passed before it went out.",
            ],
            NO_RESULT,
            id="deadline passed after an acceptance",
        ),
        pytest.param(
            refused_before_the_forward,
            "Accepted, never went out",
            "What did not go out",
            ACCEPTED_STEP,
            [
                *("stop", STOPPED, "Never went out"),
                "Refused by reststroke, July 1, 2026, 10:06 a.m.",
                (
                    "The arguments of the call no longer match the declaration of "
                    "the tool."
                ),
            ],
            NO_RESULT,
            id="refused after an acceptance",
        ),
        pytest.param(
            accepted_by_a_rule_then_refused,
            "Accepted, never went out",
            "What did not go out",
            ["on", "", "Accepted", BY_RULE],
            [
                *("stop", STOPPED, "Never went out"),
                "Refused by reststroke, July 1, 2026, 10:06 a.m.",
                "The agent is disabled.",
            ],
            NO_RESULT,
            id="refused after a rule accepted it",
        ),
    ],
)
def test_each_state_of_a_call_says_where_the_call_is_and_who_decided(
    known, tool, decider, build, line, goes, decision, tool_step, result
):
    steps = steps_of(build(known, tool, decider), decider)

    assert (steps.line, steps.goes) == (line, goes)
    assert told(steps.decision) == decision
    assert told(steps.tool) == tool_step
    assert told(steps.result) == result


def test_an_expired_call_that_one_person_had_accepted_stops_at_the_decision(
    known, tool, decider
):
    call = expired_after_an_acceptance(known, tool, decider)
    Call.objects.filter(pk=call.pk).update(deadline=DECIDED)

    steps = steps_of(call, decider)

    assert steps.line == "Expired, nothing went out"
    assert told(steps.decision) == [
        *("stop", STOPPED, "Expired"),
        "Not accepted before July 1, 2026, 10:05 a.m.",
    ]
    assert told(steps.tool) == NOT_GONE


def test_an_acceptance_by_two_persons_names_both(known, tool, decider):
    call = arrive()
    Call.objects.filter(pk=call.pk).update(approvals_needed=2)
    accepted_by(call, person("first", tool))
    accepted_by(call, decider)

    steps = steps_of(call, decider)

    assert steps.decision.lines == (
        "by first and decider (you), July 1, 2026, 10:05 a.m.",
    )


def test_a_decision_of_a_rule_with_no_known_version_names_the_rule_alone(
    known, tool, decider
):
    call = refused_by_a_rule(known, tool, decider)
    Decision.objects.update(rule_version=None)

    assert steps_of(call, decider).decision.lines == (
        "by rule 12, July 1, 2026, 10:05 a.m.",
    )


def test_a_gone_call_that_lost_its_audit_entries_keeps_its_steps_without_their_times(
    known, tool, decider
):
    call = reported("succeeded")(known, tool, decider)
    with _allow_purge():
        AuditEntry.objects.filter(call=call).delete()

    steps = steps_of(call, decider)

    assert told(steps.tool) == ["on", "", "Gone to the tool"]
    assert told(steps.result) == ["on", "Finished", "Succeeded"]


@pytest.mark.parametrize(
    ("code", "emptied", "reason", "agent_got"),
    [
        ("other", False, "Other\nToo late", "The agent gets only the reason."),
        ("", False, "Too late", "The agent could read this text."),
        (
            "",
            True,
            "Emptied: the content was emptied, it was not sent empty.",
            "",
        ),
    ],
    ids=["a-code", "a-text-before-the-codes", "a-text-before-the-codes-emptied"],
)
def test_a_refusal_by_a_person_says_what_the_agent_got_of_its_reason(
    known, tool, decider, code, emptied, reason, agent_got
):
    call = refused_by_another_person(known, tool, decider)
    Decision.objects.update(reason_code=code)
    if emptied:
        empty_content(0, now=timezone.now() + timedelta(days=2))

    step = steps_of(call, decider).decision

    assert (step.reason, step.agent_got) == (reason, agent_got)


@pytest.mark.parametrize(
    ("code", "which_value"),
    [
        ("other", ()),
        (
            "wrong_value",
            ("Tell the agent which value to correct: it does not know it.",),
        ),
    ],
)
def test_the_requester_of_a_refused_call_is_told_to_ask_the_agent(
    known, tool, decider, code, which_value
):
    call = refused_by_another_person(known, tool, decider)
    Decision.objects.update(reason_code=code)

    assert steps_of(call, known).decision.advice == (
        "Refused by mistake? Ask the agent to make the call again.",
        *which_value,
    )


def waits_for_another_person(known, tool, decider):
    call = arrive()
    Call.objects.filter(pk=call.pk).update(approvals_needed=2)
    accepted_by(call, decider)
    return call


@pytest.mark.parametrize(
    ("build", "text"),
    [
        pytest.param(waits_for_another_person, "Not gone out yet", id="waiting"),
        pytest.param(accepted_not_forwarded, "Not gone out yet", id="accepted"),
        pytest.param(accepted_and_late, "Nothing went out", id="accepted and late"),
        pytest.param(forwarded_by_the_reader, "Result not known yet", id="gone"),
        pytest.param(refused_before_the_forward, "Nothing went out", id="closed"),
    ],
)
def test_a_row_says_what_the_tool_did_with_a_call(known, tool, decider, build, text):
    call = Call.objects.get(pk=build(known, tool, decider).pk)

    with translation.override("en"):
        assert tool_text(call) == text
