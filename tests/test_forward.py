import threading
from datetime import timedelta

import pytest
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.test import Client
from django.urls import reverse
from requesters import make_requester

from reststroke import forwards
from reststroke.decisions import (
    DEADLINE_PASSED,
    FINGERPRINT_MISMATCH,
    DecisionRefused,
    decide,
)
from reststroke.expiries import expire_calls
from reststroke.models import (
    Agent,
    AuditEntry,
    Call,
    Decision,
    DecisionRight,
    Rule,
    Tool,
)
from reststroke.rights import DECLARATION_CHANGED, TARGET_NOT_VISIBLE, TOOL_REMOVED
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

BODY = {
    "agent": "assistant",
    "requester": "requester",
    "server": "docs",
    "tool": "search",
    "arguments": {"query": "arguments-7f3a"},
    "session_reference": "session-1",
    "origin_reference": "origin-1",
}


@pytest.fixture
def gate():
    return Client(enforce_csrf_checks=True)


@pytest.fixture
def tool():
    return Tool.objects.create(
        server="docs", name="search", sends_data_out=False, arguments=OPEN
    )


@pytest.fixture
def known(tool):
    Agent.objects.create(name="assistant")
    make_requester(tool)


@pytest.fixture
def decider(tool):
    group = Group.objects.create(name="deciders")
    DecisionRight.objects.create(tool=tool, group=group)
    user = get_user_model().objects.create_user("decider")
    user.groups.add(group)
    return user


def arrive(gate):
    response = gate.post(
        reverse("reststroke:arrival"), BODY, content_type="application/json"
    )
    assert response.status_code == 201
    return Call.objects.get(pk=response.json()["call"])


def forward(gate, call_id):
    return gate.post(
        reverse("reststroke:forward", args=[call_id]),
        {},
        content_type="application/json",
    )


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


def change_arguments(call):
    Call.objects.filter(pk=call.pk).update(arguments={"query": "changed-7f3a"})


def test_an_accepted_call_is_forwarded_once(gate, known, decider):
    call = accepted_call(gate, decider)
    entries = AuditEntry.objects.filter(call=call).count()

    first = forward(gate, call.pk)

    assert first.status_code == 200
    assert first["Content-Type"] == "application/json"
    assert first.json() == {**answer(call, "yes"), "requester": "requester"}
    call.refresh_from_db()
    assert call.status == CallStatus.FORWARDED
    entry = AuditEntry.objects.filter(call=call).last()
    assert AuditEntry.objects.filter(call=call).count() == entries + 1
    assert entry.actor is None
    assert entry.old_status == CallStatus.ACCEPTED
    assert entry.new_status == CallStatus.FORWARDED
    assert entry.reason_code == ""
    assert entry.fingerprint == call.fingerprint

    second = forward(gate, call.pk)

    assert second.json() == answer(call, "no", "")
    assert AuditEntry.objects.filter(call=call).count() == entries + 1


def test_a_call_accepted_by_a_rule_is_forwarded(gate, known, tool):
    Rule.objects.create(tool=tool, effect=Rule.Effect.ACCEPT)
    call = arrive(gate)
    assert call.status == CallStatus.ACCEPTED
    assert call.decisions.get().decided_by is None

    assert forward(gate, call.pk).json() == {
        **answer(call, "yes"),
        "requester": "requester",
    }

    call.refresh_from_db()
    assert call.status == CallStatus.FORWARDED
    assert forward(gate, call.pk).json() == answer(call, "no", "")


def test_a_forwarded_call_answers_no(gate, known, decider):
    call = accepted_call(gate, decider)
    forward(gate, call.pk)

    response = gate.get(reverse("reststroke:answer", args=[call.pk]))

    assert response.status_code == 200
    assert response.json() == answer(call, "no", "")


def test_a_call_changed_after_acceptance_goes_back_to_waiting(
    gate, known, decider, settings
):
    call = accepted_call(gate, decider)
    deadline = call.deadline
    settings.RESTSTROKE_DEADLINE_SECONDS = 60
    change_arguments(call)

    response = forward(gate, call.pk)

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
    later = gate.get(reverse("reststroke:answer", args=[call.pk]))
    assert later.json() == answer(call, "pending")


def rule_accepted_then_changed(gate, tool):
    Rule.objects.create(tool=tool, effect=Rule.Effect.ACCEPT)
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

    assert forward(gate, call.pk).json() == answer(call, "pending")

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
    forward(gate, call.pk)

    assert expire_calls() == 1

    assert Call.objects.get(pk=call.pk).status == CallStatus.EXPIRED
    later = gate.get(reverse("reststroke:answer", args=[call.pk]))
    assert later.json() == answer(call, "no", DEADLINE_PASSED)


def test_a_call_that_waits_again_can_be_refused_but_not_accepted(
    gate, known, tool, decider
):
    call = rule_accepted_then_changed(gate, tool)
    forward(gate, call.pk)
    waiting = Call.objects.get(pk=call.pk)
    seen = waiting.compute_fingerprint()

    with pytest.raises(DecisionRefused) as refused:
        decide(waiting, decider, Decision.Outcome.ACCEPTED, fingerprint=seen)
    assert refused.value.reason_code == FINGERPRINT_MISMATCH

    decide(waiting, decider, Decision.Outcome.REFUSED, fingerprint=seen)
    assert Call.objects.get(pk=call.pk).status == CallStatus.REFUSED


def test_the_forward_compares_with_the_fingerprint_of_the_acceptance(
    gate, known, decider
):
    call = accepted_call(gate, decider)
    Decision.objects.filter(call=call).update(fingerprint="0" * 64)

    assert forward(gate, call.pk).json() == answer(call, "pending")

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

    response = forward(gate, call.pk)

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


@pytest.mark.parametrize("outcome", [None, Decision.Outcome.REFUSED])
def test_a_pending_or_refused_call_is_not_forwarded(gate, known, decider, outcome):
    call = arrive(gate)
    if outcome is not None:
        decide(
            call, decider, outcome, reason="reason-7f3a", fingerprint=call.fingerprint
        )
    call.refresh_from_db()
    status = call.status
    entries = AuditEntry.objects.filter(call=call).count()
    expected = (
        answer(call, "pending")
        if outcome is None
        else answer(call, "no", "reason-7f3a")
    )

    response = forward(gate, call.pk)

    assert response.json() == expected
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


@pytest.mark.parametrize("identifier", ["next", "abc", "9" * 30])
def test_an_unknown_call_cannot_be_forwarded(gate, known, decider, identifier):
    call = accepted_call(gate, decider)
    if identifier == "next":
        identifier = str(call.pk + 1)

    response = forward(gate, identifier)

    assert response.status_code == 404
    assert response.json() == {"error": "unknown_call"}
    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED


def test_a_get_on_the_forward_is_not_allowed(gate, known, decider):
    call = accepted_call(gate, decider)

    response = gate.get(reverse("reststroke:forward", args=[call.pk]))

    assert response.status_code == 405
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
    results = []

    def run():
        try:
            results.append(
                forward(Client(enforce_csrf_checks=True), call.pk).json()["answer"]
            )
        finally:
            connection.close()

    threads = [threading.Thread(target=run) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert not any(thread.is_alive() for thread in threads)

    assert sorted(results) == ["no", "yes"]
    entries = AuditEntry.objects.filter(call=call, new_status=CallStatus.FORWARDED)
    assert entries.count() == 1
