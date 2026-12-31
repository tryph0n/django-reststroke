import threading
from datetime import timedelta

import pytest
from arrival_requests import (
    arrival_answer,
    change_arguments,
    get_answer,
    post_forward,
)
from django.urls import reverse
from gate_keys import gate_client
from race_threads import run_threads
from requesters import make_known
from rules import rule_in_force
from tools import allow_decisions, person, reviewed_tool, search_tool

from reststroke.calls import forwards
from reststroke.calls.decisions import FINGERPRINT_MISMATCH, DecisionRefused, decide
from reststroke.calls.expiries import expire_calls
from reststroke.models import (
    AuditEntry,
    Call,
    Decision,
    Rule,
    Tool,
)
from reststroke.rights import DECLARATION_CHANGED, TARGET_NOT_VISIBLE, TOOL_REMOVED
from reststroke.statuses import CallStatus
from reststroke.tools.definitions import store_definitions
from reststroke.utils.codes import DEADLINE_PASSED

pytestmark = pytest.mark.django_db


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    make_known(tool)


@pytest.fixture
def decider(tool):
    return person("decider", tool)


def arrive(gate):
    return Call.objects.get(pk=arrival_answer(gate)["call"])


def answer(call, word, reason=None):
    body = {"call": str(call.pk), "answer": word}
    if word == "pending":
        body["deadline"] = Call.objects.get(pk=call.pk).deadline.isoformat()
    if reason is not None:
        body["reason"] = reason
    return body


def accepted_call(gate, decider):
    call = arrive(gate)
    decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)
    return Call.objects.get(pk=call.pk)


def test_an_accepted_call_is_forwarded_once(gate, known, decider):
    call = accepted_call(gate, decider)
    entries = AuditEntry.objects.filter(call=call).count()
    before = get_answer(call.pk, gate).json()

    first = post_forward(call.pk, gate)

    assert first.status_code == 200
    assert first["Content-Type"] == "application/json"
    assert first.json() == {
        **answer(call, "yes"),
        "requester": "requester",
        "stable_id": str(call.stable_id),
    }
    assert "stable_id" not in before
    assert "stable_id" not in get_answer(call.pk, gate).json()
    call.refresh_from_db()
    assert call.status == CallStatus.FORWARDED
    entry = AuditEntry.objects.filter(call=call).last()
    assert AuditEntry.objects.filter(call=call).count() == entries + 1
    assert entry.actor is None
    assert entry.old_status == CallStatus.ACCEPTED
    assert entry.new_status == CallStatus.FORWARDED
    assert entry.reason_code == ""
    assert entry.fingerprint == call.fingerprint

    second = post_forward(call.pk, gate)

    assert second.json() == answer(call, "no", "")
    assert AuditEntry.objects.filter(call=call).count() == entries + 1


def test_a_call_changed_after_acceptance_goes_back_to_waiting(
    gate, known, decider, settings
):
    call = accepted_call(gate, decider)
    deadline = call.deadline
    settings.RESTSTROKE_DEADLINE_SECONDS = 60
    change_arguments(call)

    response = post_forward(call.pk, gate)

    assert response.status_code == 200
    assert response.json() == answer(call, "pending")
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert call.deadline == deadline
    entry = AuditEntry.objects.filter(call=call).last()
    assert entry.actor is None
    assert entry.old_status == CallStatus.ACCEPTED
    assert entry.new_status == CallStatus.PENDING
    assert entry.reason_code == FINGERPRINT_MISMATCH
    assert entry.fingerprint == call.compute_fingerprint()
    assert entry.fingerprint != call.fingerprint
    later = get_answer(call.pk, gate)
    assert later.json() == answer(call, "pending")


def rule_accepted_then_changed(gate, tool):
    rule_in_force(tool, Rule.Effect.ACCEPT)
    call = arrive(gate)
    assert (call.status, call.deadline) == (CallStatus.ACCEPTED, None)
    change_arguments(call)
    return call


def test_a_call_accepted_by_a_rule_gets_a_deadline_when_it_waits_again(
    gate, known, tool, settings
):
    settings.RESTSTROKE_DEADLINE_SECONDS = 3600
    call = rule_accepted_then_changed(gate, tool)
    found = Call.objects.get(pk=call.pk).compute_fingerprint()

    assert post_forward(call.pk, gate).json() == answer(call, "pending")

    waiting = Call.objects.get(pk=call.pk)
    assert waiting.status == CallStatus.PENDING
    assert waiting.deadline == call.created_at + timedelta(seconds=3600)
    assert waiting.fingerprint == call.fingerprint
    entry = waiting.audit_entries.order_by("pk").last()
    assert (entry.reason_code, entry.fingerprint) == (FINGERPRINT_MISMATCH, found)


def test_a_call_that_waits_again_expires_after_its_deadline(
    gate, known, tool, settings
):
    settings.RESTSTROKE_DEADLINE_SECONDS = 0
    call = rule_accepted_then_changed(gate, tool)
    post_forward(call.pk, gate)

    assert expire_calls() == 1

    assert Call.objects.get(pk=call.pk).status == CallStatus.EXPIRED
    later = get_answer(call.pk, gate)
    assert later.json() == answer(call, "no", DEADLINE_PASSED)


def test_a_call_that_waits_again_can_be_refused_but_not_accepted(
    gate, known, tool, decider
):
    call = rule_accepted_then_changed(gate, tool)
    post_forward(call.pk, gate)
    waiting = Call.objects.get(pk=call.pk)
    seen = waiting.compute_fingerprint()

    with pytest.raises(DecisionRefused) as refused:
        decide(waiting, decider, Decision.Outcome.ACCEPTED, fingerprint=seen)
    assert refused.value.reason_code == FINGERPRINT_MISMATCH

    decide(
        waiting,
        decider,
        Decision.Outcome.REFUSED,
        fingerprint=seen,
        reason_code="not_requested",
    )
    assert Call.objects.get(pk=call.pk).status == CallStatus.REFUSED


def test_the_forward_compares_with_the_fingerprint_of_the_acceptance(
    gate, known, decider
):
    call = accepted_call(gate, decider)
    Decision.objects.filter(call=call).update(fingerprint="0" * 64)

    assert post_forward(call.pk, gate).json() == answer(call, "pending")

    call.refresh_from_db()
    assert call.status == CallStatus.PENDING


@pytest.mark.parametrize(
    ("change", "code", "reason"),
    [
        (lambda tool: tool.delete(), TOOL_REMOVED, TOOL_REMOVED),
        (
            lambda tool: Tool.objects.filter(pk=tool.pk).update(arguments={}),
            DECLARATION_CHANGED,
            DECLARATION_CHANGED,
        ),
        (
            lambda tool: Tool.objects.filter(pk=tool.pk).update(
                arguments={"query": {"type": "string", "target": True, "max_length": 4}}
            ),
            DECLARATION_CHANGED,
            TARGET_NOT_VISIBLE,
        ),
    ],
    ids=["tool-removed", "declaration-changed", "declaration-changed-with-target"],
)
def test_a_removed_tool_or_a_changed_declaration_refuses_the_forward(
    gate, known, decider, tool, change, code, reason
):
    call = accepted_call(gate, decider)
    change(tool)

    response = post_forward(call.pk, gate)

    assert response.status_code == 200
    assert response.json() == answer(call, "no", reason)
    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED
    entry = AuditEntry.objects.filter(call=call).last()
    assert (entry.old_status, entry.new_status) == (
        CallStatus.ACCEPTED,
        CallStatus.REFUSED,
    )
    assert entry.reason_code == code
    assert entry.actor is None
    assert entry.fingerprint == call.compute_fingerprint()
    assert (
        AuditEntry.objects.filter(
            call=call, old_status=CallStatus.ACCEPTED, new_status=CallStatus.REFUSED
        ).count()
        == 1
    )
    assert call.decisions.count() == 1


def test_a_pending_call_is_not_forwarded(gate, known):
    call = arrive(gate)
    status = call.status
    entries = AuditEntry.objects.filter(call=call).count()

    response = post_forward(call.pk, gate)

    assert response.json() == answer(call, "pending")
    call.refresh_from_db()
    assert call.status == status
    assert AuditEntry.objects.filter(call=call).count() == entries


def test_the_forward_needs_the_json_media_type(gate, known, decider):
    call = accepted_call(gate, decider)

    response = gate.post(
        reverse("reststroke:forward", args=[call.pk]),
        "",
        content_type="text/plain",
    )

    assert response.status_code == 415
    assert response.json() == {"error": "unsupported_media_type"}
    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED


@pytest.mark.parametrize("identifier", ["next", "abc"])
def test_an_unknown_call_cannot_be_forwarded(gate, known, decider, identifier):
    call = accepted_call(gate, decider)
    if identifier == "next":
        identifier = str(call.pk + 1)

    response = post_forward(identifier, gate)

    assert response.status_code == 404
    assert response.json() == {"error": "unknown_call"}
    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED


@pytest.mark.django_db(transaction=True)
def test_two_forwards_at_once_forward_once(gate, known, decider, monkeypatch):
    call = accepted_call(gate, decider)
    barrier = threading.Barrier(2, timeout=1)
    original = forwards.Call.compute_fingerprint

    def compute_then_wait(self):
        result = original(self)
        try:
            barrier.wait()
        except threading.BrokenBarrierError:
            pass
        return result

    monkeypatch.setattr(forwards.Call, "compute_fingerprint", compute_then_wait)

    def run():
        client = gate_client(enforce_csrf_checks=True)
        return post_forward(call.pk, client).json()["answer"]

    results = run_threads(run, run)

    assert sorted(results) == ["no", "yes"]
    entries = AuditEntry.objects.filter(call=call, new_status=CallStatus.FORWARDED)
    assert entries.count() == 1


@pytest.mark.parametrize(
    "by_requester", [False, True], ids=["other person", "requester"]
)
def test_a_call_held_for_the_tool_list_is_accepted_and_forwarded(
    gate, tool, by_requester
):
    requester = make_known(tool, agent_right=False)
    rule_in_force(tool, Rule.Effect.ACCEPT)
    if by_requester:
        acceptor = requester
        allow_decisions(requester, tool)
    else:
        acceptor = person("decider", tool)
    call = arrive(gate)
    assert call.status == CallStatus.PENDING

    decide(call, acceptor, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)

    assert post_forward(call.pk, gate).json()["answer"] == "yes"
    call.refresh_from_db()
    assert call.status == CallStatus.FORWARDED


SERVED = {"description": "Finds a text.", "inputSchema": {"type": "object"}}
TO_REVIEW = "tool_to_review"


def rule_accepted_call(gate):
    rule_in_force(Tool.objects.get(name="search"), Rule.Effect.ACCEPT)
    call = arrive(gate)
    assert call.status == CallStatus.ACCEPTED
    return call


def test_a_tool_to_review_refuses_the_forward_of_a_call_that_a_rule_accepted(
    gate, known
):
    call = rule_accepted_call(gate)
    store_definitions("docs", {"search": SERVED})
    assert Tool.objects.get(name="search").to_review
    decisions = call.decisions.count()

    response = post_forward(call.pk, gate)

    assert response.json() == answer(call, "no", TO_REVIEW)
    assert get_answer(call.pk, gate).json() == answer(call, "no", TO_REVIEW)
    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED
    entry = call.audit_entries.order_by("pk").last()
    assert (entry.old_status, entry.new_status) == (
        CallStatus.ACCEPTED,
        CallStatus.REFUSED,
    )
    assert (entry.actor, entry.reason_code) == (None, TO_REVIEW)
    assert entry.fingerprint == call.compute_fingerprint()
    assert call.decisions.count() == decisions


@pytest.mark.parametrize(
    ("by_rule", "to_review", "status"),
    [
        (False, True, CallStatus.FORWARDED),
        (True, False, CallStatus.FORWARDED),
    ],
    ids=["accepted-by-a-person", "tool-not-to-review"],
)
def test_the_review_stops_only_a_call_that_a_rule_accepted(
    gate, known, decider, by_rule, to_review, status
):
    call = rule_accepted_call(gate) if by_rule else accepted_call(gate, decider)
    if to_review:
        store_definitions("docs", {"search": SERVED})

    post_forward(call.pk, gate)

    call.refresh_from_db()
    assert call.status == status


visible = {"to": True, "calls": 0}


def sees_by_switch(user, target):
    visible["calls"] += 1
    return visible["to"]


def deactivate_requester(requester):
    requester.is_active = False
    requester.save()


def hide_the_target(requester):
    visible["to"] = False


@pytest.mark.parametrize(
    ("change", "code", "host_calls"),
    [
        (deactivate_requester, "inactive_requester", 0),
        (hide_the_target, TO_REVIEW, 0),
    ],
    ids=["inactive-requester-first", "review-before-the-target"],
)
def test_the_review_check_runs_after_the_requester_and_before_the_targets(
    gate, settings, change, code, host_calls
):
    settings.RESTSTROKE_TARGET_VISIBILITY = {"docs/read": f"{__name__}.sees_by_switch"}
    visible.update({"to": True, "calls": 0})
    read = reviewed_tool(
        server="docs",
        name="read",
        sends_data_out=False,
        arguments={"query": {"type": "string", "target": True}},
    )
    requester = make_known(read)
    rule_in_force(read, Rule.Effect.ACCEPT)
    call = Call.objects.get(pk=arrival_answer(gate, tool="read")["call"])
    assert call.status == CallStatus.ACCEPTED
    store_definitions("docs", {"read": SERVED})
    change(requester)
    visible["calls"] = 0

    post_forward(call.pk, gate)

    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED
    assert call.audit_entries.order_by("pk").last().reason_code == code
    assert visible["calls"] == host_calls


LARGE_NUMBERS = {"big": 1e23, "limit": 1.5e300}


def test_a_call_with_large_numbers_is_accepted_by_a_person_and_forwarded(
    gate, known, decider
):
    call = Call.objects.get(pk=arrival_answer(gate, arguments=LARGE_NUMBERS)["call"])
    assert call.status == CallStatus.PENDING

    decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)

    assert post_forward(call.pk, gate).json()["answer"] == "yes"


def test_a_call_with_a_large_number_that_a_rule_accepts_is_forwarded(gate, known, tool):
    rule_in_force(tool, Rule.Effect.ACCEPT)
    call = Call.objects.get(pk=arrival_answer(gate, arguments=LARGE_NUMBERS)["call"])
    assert call.status == CallStatus.ACCEPTED

    assert post_forward(call.pk, gate).json()["answer"] == "yes"
    call.refresh_from_db()
    assert call.status == CallStatus.FORWARDED
