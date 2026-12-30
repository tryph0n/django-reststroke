import logging
from io import StringIO

import pytest
from arrival_requests import arrival_answer, post_forward
from django.core.management import call_command
from django.db import DatabaseError, transaction
from django.urls import reverse
from gate_helpers import logged_fields
from requesters import make_known
from rules import rule_in_force
from tools import person, search_tool

from reststroke.calls.decisions import ALREADY_DECIDED, DecisionRefused, decide
from reststroke.models import Agent, AuditEntry, Call, Decision, Rule
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

LOGGER = "reststroke.transitions"


@pytest.fixture
def tool():
    tool = search_tool()
    make_known(tool)
    return tool


@pytest.fixture
def lines(caplog, django_capture_on_commit_callbacks):
    """Return a function that runs ``step`` and gives the lines of the logger."""

    def run(step):
        caplog.clear()
        with (
            caplog.at_level(logging.INFO, logger=LOGGER),
            django_capture_on_commit_callbacks(execute=True),
        ):
            step()
        return [r.getMessage() for r in caplog.records if r.name == LOGGER]

    return run


def arrive(gate, **changes):
    return Call.objects.get(pk=arrival_answer(gate, **changes)["call"])


def test_each_transition_of_a_call_writes_one_line_with_identifiers_only(
    gate, tool, lines
):
    decider = person("decider", tool)
    made = []
    [arrival] = lines(lambda: made.append(arrive(gate)))
    call = made[0]
    [decision] = lines(
        lambda: decide(
            call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint
        )
    )
    [forward] = lines(lambda: post_forward(call.pk, gate))

    assert (
        arrival
        == f"call {call.pk}: (new) -> pending, reason=- actor=- rule=- rule_version=-"
    )
    assert decision == (
        f"call {call.pk}: pending -> accepted, reason=- actor={decider.pk} "
        "rule=- rule_version=-"
    )
    assert forward.startswith(f"call {call.pk}: accepted -> forwarded, reason=")
    for line in (arrival, decision, forward):
        assert "arguments-7f3a" not in line


def test_the_details_of_a_refusal_go_in_no_log_line_and_no_audit_entry(
    gate, tool, caplog, django_capture_on_commit_callbacks
):
    decider = person("decider", tool)
    call = arrive(gate)

    with (
        caplog.at_level(logging.DEBUG),
        django_capture_on_commit_callbacks(execute=True),
    ):
        decide(
            call,
            decider,
            Decision.Outcome.REFUSED,
            "details-7f3a",
            fingerprint=call.fingerprint,
            reason_code="other",
        )

    assert f"call {call.pk}: pending -> refused" in caplog.text
    assert "details-7f3a" not in caplog.text
    assert "details-7f3a" not in str(list(AuditEntry.objects.values()))


def test_the_record_of_a_transition_names_the_call_by_both_identifiers(
    gate, tool, caplog, django_capture_on_commit_callbacks
):
    decider = person("decider", tool)
    call = arrive(gate)
    caplog.clear()

    with (
        caplog.at_level(logging.INFO, logger=LOGGER),
        django_capture_on_commit_callbacks(execute=True),
    ):
        decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)

    assert logged_fields(caplog, "call_transition") == [
        {
            "reststroke_event": "call_transition",
            "reststroke_call_id": str(call.pk),
            "reststroke_stable_id": str(call.stable_id),
            "reststroke_old_status": "pending",
            "reststroke_new_status": "accepted",
            "reststroke_actor_id": decider.pk,
        }
    ]


def test_a_call_that_a_rule_decides_writes_the_rule_in_its_line(gate, tool, lines):
    rule = rule_in_force(tool, Rule.Effect.ACCEPT)
    made = []

    [line] = lines(lambda: made.append(arrive(gate)))

    assert made[0].status == CallStatus.ACCEPTED
    assert "-> accepted, reason=" in line
    assert f"rule={rule.pk} rule_version={rule.in_force.number}" in line


def test_a_call_that_waits_for_a_used_up_budget_gives_its_rule_and_its_reason_code(
    gate, tool, caplog, django_capture_on_commit_callbacks
):
    rule = rule_in_force(tool, Rule.Effect.ACCEPT, daily_budget=0)

    with (
        caplog.at_level(logging.INFO, logger=LOGGER),
        django_capture_on_commit_callbacks(execute=True),
    ):
        arrive(gate)

    [fields] = logged_fields(caplog, "call_transition")
    assert fields["reststroke_rule_id"] == str(rule.pk)
    assert fields["reststroke_rule_version"] == rule.in_force.number
    assert fields["reststroke_reason_code"] == "daily_budget_used_up"


def test_the_expiry_and_the_stop_of_an_agent_write_a_line_each(
    gate, tool, settings, lines
):
    settings.RESTSTROKE_DEADLINE_SECONDS = 0
    late = arrive(gate, origin_reference="origin-late")
    settings.RESTSTROKE_DEADLINE_SECONDS = 3600
    open_call = arrive(gate, origin_reference="origin-open")

    [expired] = lines(lambda: call_command("expire_calls", stdout=StringIO()))
    agent = Agent.objects.get()
    agent.is_active = False
    [stopped] = lines(agent.save)

    assert expired.startswith(f"call {late.pk}: pending -> expired, reason=")
    assert stopped.startswith(f"call {open_call.pk}: pending -> refused, reason=")


def test_an_entry_that_keeps_the_status_writes_no_line(gate, tool, lines):
    decider = person("decider", tool)
    call = arrive(gate)
    decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)
    call.refresh_from_db()
    post_forward(call.pk, gate)

    def refused_decision_then_outcome():
        with pytest.raises(DecisionRefused, match=ALREADY_DECIDED):
            decide(
                call,
                decider,
                Decision.Outcome.REFUSED,
                fingerprint="",
                reason_code="not_requested",
            )
        gate.post(
            reverse("reststroke:outcome", args=[call.pk]),
            {"outcome": "succeeded"},
            content_type="application/json",
        )

    assert lines(refused_decision_then_outcome) == []
    assert call.audit_entries.count() > 3


def test_a_cancelled_transition_writes_no_line(gate, tool, lines):
    call = arrive(gate)

    def cancelled():
        with pytest.raises(DatabaseError), transaction.atomic():
            call.move_to(
                CallStatus.EXPIRED, fingerprint=call.fingerprint, reason_code="x"
            )
            raise DatabaseError("cancelled after the entry")

    assert lines(cancelled) == []
    assert Call.objects.get(pk=call.pk).status == CallStatus.PENDING
    assert call.audit_entries.count() == 1
