import threading
from datetime import timedelta

import pytest
from arrival_requests import post_forward
from audit_purge_rows import MIDNIGHT, NOW, SECOND, a_call, pks
from django.db import transaction
from race_threads import start_threads

from reststroke import audit_purge as audit
from reststroke.audit_purge import purge_audit
from reststroke.models import Agent, AuditEntry, Call, Decision
from reststroke.statuses import CallStatus

OLD = MIDNIGHT - timedelta(days=10)


def entry(call, at, status=CallStatus.PENDING):
    return AuditEntry.objects.create(
        call=call, created_at=at, new_status=status, old_status=status
    )


def decision(call, by, outcome="refused"):
    return Decision.objects.create(call=call, outcome=outcome, decided_by=by)


def old_call(world, status, outcome="", last=OLD):
    """Make a call with two entries, the last one at ``last``, and a decision."""
    call = a_call(world)
    Call.objects.filter(pk=call.pk).update(status=status, outcome=outcome)
    entry(call, OLD - SECOND)
    entry(call, last)
    decision(call, world["bob"])
    return call


@pytest.mark.parametrize(
    ("status", "outcome", "last", "goes"),
    [
        (CallStatus.REFUSED, "", OLD, True),
        (CallStatus.EXPIRED, "", OLD, True),
        (CallStatus.ACCEPTED, "", OLD, True),
        (CallStatus.FORWARDED, "succeeded", OLD, True),
        (CallStatus.REFUSED, "", MIDNIGHT - SECOND, True),
        (CallStatus.REFUSED, "", MIDNIGHT, False),
        (CallStatus.ACCEPTED, "", MIDNIGHT + SECOND, False),
        (CallStatus.PENDING, "", OLD, False),
        (CallStatus.FORWARDED, "", OLD, False),
    ],
    ids=[
        "refused",
        "expired",
        "accepted-not-sent",
        "forwarded-with-outcome",
        "last-entry-one-second-before-the-cut",
        "last-entry-at-the-cut",
        "accepted-with-a-late-entry",
        "pending",
        "forwarded-with-no-outcome",
    ],
)
def test_a_call_goes_with_its_entries_and_decisions_or_stays_with_all_of_them(
    status, outcome, last, goes, world
):
    call = old_call(world, status, outcome, last)
    entries, decisions = pks(AuditEntry), pks(Decision)
    counts = purge_audit(0, now=NOW)
    if goes:
        assert (counts["call"], counts["auditentry"], counts["decision"]) == (1, 2, 1)
        assert (pks(Call), pks(AuditEntry), pks(Decision)) == (set(), set(), set())
    else:
        assert (counts["call"], counts["auditentry"], counts["decision"]) == (0, 0, 0)
        assert pks(Call) == {call.pk}
        assert (pks(AuditEntry), pks(Decision)) == (entries, decisions)


def test_a_purged_accepted_call_gets_unknown_call_on_a_send(world):
    call = old_call(world, CallStatus.ACCEPTED)
    purge_audit(0, now=NOW)
    response = post_forward(call.pk)
    assert response.status_code == 404
    assert response.json() == {"error": "unknown_call"}


def test_a_run_stopped_between_two_batches_leaves_no_call_without_its_entries(
    world, monkeypatch
):
    for _ in range(3):
        old_call(world, CallStatus.REFUSED)
    monkeypatch.setattr(audit, "BATCH_SIZE", 1)
    real = audit._allow_purge
    opened = []

    def stop_on_second_batch():
        opened.append(1)
        if len(opened) == 2:
            raise RuntimeError("stopped")
        return real()

    monkeypatch.setattr(audit, "_allow_purge", stop_on_second_batch)
    with pytest.raises(RuntimeError):
        purge_audit(0, now=NOW)
    left = pks(Call)
    assert len(left) == 2
    assert {e.call_id for e in AuditEntry.objects.all()} == left
    assert {d.call_id for d in Decision.objects.all()} == left
    monkeypatch.setattr(audit, "_allow_purge", real)
    assert purge_audit(0, now=NOW)["call"] == 2
    assert pks(Call) == set()


def test_two_runs_at_once_remove_each_call_once(world, transactional_db, monkeypatch):
    for _ in range(12):
        old_call(world, CallStatus.REFUSED)
    monkeypatch.setattr(audit, "BATCH_SIZE", 2)
    first, second = start_threads(
        lambda: purge_audit(0, now=NOW), lambda: purge_audit(0, now=NOW)
    ).join()
    assert first["call"] + second["call"] == 12
    assert first["auditentry"] + second["auditentry"] == 24
    assert first["decision"] + second["decision"] == 12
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


def test_stopping_an_agent_whose_old_accepted_call_was_removed_ends_with_no_error(
    world,
):
    old_call(world, CallStatus.ACCEPTED)
    purge_audit(0, now=NOW)
    agent = Agent.objects.get(pk=world["agent"].pk)
    agent.is_active = False
    agent.save(update_fields=["is_active"])
    assert pks(AuditEntry) == set()
