import threading

import pytest
from audit_purge_rows import (
    MIDNIGHT,
    NOW,
    OLD,
    SECOND,
    entry,
    hold_after_first_batch,
    old_call,
    pks,
    stop_on_second_batch,
)
from django.db import transaction
from race_threads import a_connection_waits_for_a_lock, start_threads

from reststroke import audit_purge as audit
from reststroke import retention
from reststroke.audit_purge import purge_audit
from reststroke.models import Agent, AuditEntry, Call, Decision
from reststroke.statuses import CallStatus


@pytest.mark.parametrize(
    ("status", "outcome", "last", "fields"),
    [
        (CallStatus.REFUSED, "", MIDNIGHT - SECOND, {}),
        (CallStatus.EXPIRED, "", OLD, {}),
        (CallStatus.ACCEPTED, "", OLD, {}),
        (CallStatus.FORWARDED, "succeeded", OLD, {}),
        (CallStatus.REFUSED, "", OLD, {"deadline": NOW}),
        (CallStatus.ACCEPTED, "", OLD, {"deadline": NOW}),
    ],
    ids=[
        "refused-last-entry-one-second-before-the-cut",
        "expired",
        "accepted-not-sent",
        "forwarded-with-outcome",
        "refused-with-a-deadline-at-the-current-time",
        "accepted-with-a-deadline-at-the-current-time",
    ],
)
def test_an_old_call_goes_with_its_entries_and_decisions(
    status, outcome, last, fields, world
):
    old_call(world, status, outcome, last, **fields)
    counts = purge_audit(0, now=NOW)
    assert (counts["call"], counts["auditentry"], counts["decision"]) == (1, 2, 1)
    assert (pks(Call), pks(AuditEntry), pks(Decision)) == (set(), set(), set())


@pytest.mark.parametrize(
    ("status", "last", "fields"),
    [
        (CallStatus.ACCEPTED, MIDNIGHT, {}),
        (CallStatus.PENDING, OLD, {}),
        (CallStatus.FORWARDED, OLD, {}),
        (CallStatus.REFUSED, OLD, {"deadline": NOW + SECOND}),
        (CallStatus.ACCEPTED, OLD, {"deadline": NOW + SECOND}),
    ],
    ids=[
        "last-entry-at-the-cut",
        "pending",
        "forwarded-with-no-outcome",
        "refused-with-a-deadline-still-ahead",
        "accepted-with-a-deadline-still-ahead",
    ],
)
def test_a_call_that_stays_keeps_all_its_entries_and_decisions(
    status, last, fields, world
):
    call = old_call(world, status, last=last, **fields)
    entries, decisions = pks(AuditEntry), pks(Decision)
    counts = purge_audit(0, now=NOW)
    assert (counts["call"], counts["auditentry"], counts["decision"]) == (0, 0, 0)
    assert pks(Call) == {call.pk}
    assert (pks(AuditEntry), pks(Decision)) == (entries, decisions)


def test_a_failed_batch_adds_nothing_to_the_counts_and_the_next_run_goes_on(
    world, monkeypatch
):
    for _ in range(3):
        old_call(world, CallStatus.REFUSED)
    monkeypatch.setattr(retention, "BATCH_SIZE", 1)
    stop_on_second_batch(monkeypatch, after_deletes=True)
    counts = {}
    with pytest.raises(RuntimeError):
        purge_audit(0, now=NOW, counts=counts)
    assert counts == {"auditentry": 2, "decision": 1, "call": 1}
    left = pks(Call)
    assert len(left) == 2
    assert {e.call_id for e in AuditEntry.objects.all()} == left
    assert {d.call_id for d in Decision.objects.all()} == left
    monkeypatch.undo()
    assert purge_audit(0, now=NOW)["call"] == 2
    assert pks(Call) == set()


def test_a_run_does_not_wait_for_calls_that_another_run_holds(
    world, transactional_db, monkeypatch
):
    for _ in range(12):
        old_call(world, CallStatus.REFUSED)
    monkeypatch.setattr(retention, "BATCH_SIZE", 2)
    holding, go_on = threading.Event(), threading.Event()
    released = []
    real = audit._allow_purge

    def hold_the_first_batch_of_the_worker():
        if threading.current_thread() is not threading.main_thread() and (
            not holding.is_set()
        ):
            holding.set()
            released.append(go_on.wait(timeout=5))
        return real()

    monkeypatch.setattr(audit, "_allow_purge", hold_the_first_batch_of_the_worker)
    workers = start_threads(lambda: purge_audit(0, now=NOW))
    assert holding.wait(timeout=5)
    main = purge_audit(0, now=NOW)
    go_on.set()
    (worker,) = workers.join()

    assert released == [True]
    assert (main["call"], worker["call"]) == (10, 2)
    assert (main["auditentry"], worker["auditentry"]) == (20, 4)
    assert (main["decision"], worker["decision"]) == (10, 2)
    assert (pks(Call), pks(AuditEntry), pks(Decision)) == (set(), set(), set())


def test_a_call_that_another_write_holds_stays_when_that_write_adds_an_entry(
    world, transactional_db
):
    call = old_call(world, CallStatus.ACCEPTED)
    holding, go_on = threading.Event(), threading.Event()

    def write_on_the_call():
        with transaction.atomic():
            Call.objects.select_for_update().get(pk=call.pk)
            holding.set()
            go_on.wait(timeout=5)
            entry(call, NOW, CallStatus.ACCEPTED)

    writer = start_threads(write_on_the_call)
    assert holding.wait(timeout=5)
    during = purge_audit(0, now=NOW)
    go_on.set()
    writer.join()
    after = purge_audit(0, now=NOW)

    assert during["call"] == 0
    assert after["call"] == 0
    assert pks(Call) == {call.pk}
    assert AuditEntry.objects.filter(call=call).count() == 3


def test_stopping_the_agent_during_a_run_that_removes_its_old_accepted_call(
    world, transactional_db, monkeypatch
):
    old_call(world, CallStatus.ACCEPTED)
    holding, go_on = hold_after_first_batch(monkeypatch)
    purge = start_threads(lambda: purge_audit(0, now=NOW))
    assert holding.wait(timeout=5)

    def stop_agent():
        agent = Agent.objects.get(pk=world["agent"].pk)
        agent.is_active = False
        agent.save(update_fields=["is_active"])

    stopper = start_threads(stop_agent)
    assert a_connection_waits_for_a_lock()
    go_on.set()
    stopper.join()
    (counts,) = purge.join()

    assert counts["call"] == 1
    assert (pks(Call), pks(AuditEntry)) == (set(), set())
    assert not Agent.objects.get(pk=world["agent"].pk).is_active
