import threading
from contextlib import contextmanager
from io import StringIO
from types import SimpleNamespace

import pytest
from audit_purge_rows import (
    MIDNIGHT,
    NOW,
    OLD,
    SECOND,
    a_call,
    entry,
    old_call,
    pks,
)
from django.core.management import CommandError, call_command
from django.db import transaction
from race_threads import start_threads

from reststroke import content_emptying as emptying
from reststroke.audit_purge import InvalidRetention
from reststroke.content_emptying import empty_content
from reststroke.models import AgentSession, AuditEntry, Call, Decision
from reststroke.statuses import CallStatus


def filled(world, status, outcome="", last=OLD, **fields):
    """Make an old call with content, two entries and a decision with a reason."""
    call = old_call(world, status, outcome, last)
    Call.objects.filter(pk=call.pk).update(
        arguments={"to": "a@b.example"},
        requester_message="m",
        justification="j",
        evidence="e",
        origin_reference="origin-1",
        **fields,
    )
    Decision.objects.filter(call=call).update(reason="because")
    call.refresh_from_db()
    return call


def pending_like(call, **fields):
    """Make a pending call in the session of ``call``, to the same tool."""
    values = {
        "agent": call.agent,
        "requester": call.requester,
        "tool": call.tool,
        "tool_name": call.tool_name,
        "server_name": call.server_name,
        "session": call.session,
        "origin_reference": "o2",
        "fingerprint": "f" * 64,
        **fields,
    }
    return Call.objects.create(**values)


@pytest.mark.parametrize(
    ("status", "outcome", "last"),
    [
        (CallStatus.REFUSED, "", MIDNIGHT - SECOND),
        (CallStatus.EXPIRED, "", OLD),
        (CallStatus.FORWARDED, "succeeded", OLD),
    ],
    ids=["refused-last-entry-one-second-before-the-cut", "expired", "forwarded"],
)
def test_a_final_call_before_the_cut_is_emptied_and_marked_with_its_proof_kept(
    status, outcome, last, world
):
    call = filled(world, status, outcome, last)
    entries = list(AuditEntry.objects.filter(call=call).values())
    decision = Decision.objects.values().get(call=call)

    counts = empty_content(0, now=NOW)

    emptied = Call.objects.get(pk=call.pk)
    assert counts == {"call": 1, "decision": 1}
    assert (
        emptied.arguments,
        emptied.requester_message,
        emptied.justification,
        emptied.evidence,
    ) == (None, "", "", "")
    assert emptied.content_emptied_at == NOW
    assert Decision.objects.get(call=call).reason == ""
    assert (emptied.origin_reference, emptied.requester_id, emptied.fingerprint) == (
        call.origin_reference,
        call.requester_id,
        call.fingerprint,
    )
    assert list(AuditEntry.objects.filter(call=call).values()) == entries
    assert {**Decision.objects.values().get(call=call), "reason": "because"} == decision


@pytest.mark.parametrize(
    ("status", "outcome", "last"),
    [
        (CallStatus.REFUSED, "", MIDNIGHT),
        (CallStatus.PENDING, "", OLD),
        (CallStatus.ACCEPTED, "", OLD),
        (CallStatus.FORWARDED, "", OLD),
    ],
    ids=["last-entry-at-the-cut", "pending", "accepted", "forwarded-with-no-outcome"],
)
def test_a_call_that_is_not_final_or_has_an_entry_at_the_cut_keeps_its_content(
    status, outcome, last, world
):
    call = filled(world, status, outcome, last)
    counts = empty_content(0, now=NOW)
    kept = Call.objects.get(pk=call.pk)
    assert counts == {"call": 0, "decision": 0}
    assert (kept.arguments, kept.evidence, kept.content_emptied_at) == (
        {"to": "a@b.example"},
        "e",
        None,
    )
    assert Decision.objects.get(call=call).reason == "because"


def test_a_call_with_no_entry_keeps_its_content(world):
    call = a_call(world, status=CallStatus.REFUSED, evidence="e")
    assert empty_content(0, now=NOW)["call"] == 0
    assert Call.objects.get(pk=call.pk).evidence == "e"


@pytest.mark.parametrize(
    ("held_status", "same_session", "same_tool", "emptied"),
    [
        (CallStatus.REFUSED, True, True, False),
        (CallStatus.EXPIRED, True, True, True),
        (CallStatus.REFUSED, False, True, True),
        (CallStatus.REFUSED, True, False, True),
    ],
    ids=[
        "refused-with-a-pending-call-to-the-same-tool",
        "expired-is-not-held",
        "pending-call-in-another-session",
        "pending-call-to-another-tool",
    ],
)
def test_a_refused_call_waits_while_its_session_has_a_pending_call_to_the_same_tool(
    held_status, same_session, same_tool, emptied, world
):
    call = filled(world, held_status)
    pending = pending_like(
        call,
        session=(
            call.session
            if same_session
            else AgentSession.objects.create(agent=call.agent, reference="other")
        ),
        tool_name=call.tool_name if same_tool else "other-tool",
    )
    assert empty_content(0, now=NOW)["call"] == int(emptied)
    assert (Call.objects.get(pk=call.pk).content_emptied_at is not None) == emptied

    pending.delete()
    empty_content(0, now=NOW)
    assert Call.objects.get(pk=call.pk).content_emptied_at is not None


def test_a_second_run_empties_nothing_more(world):
    filled(world, CallStatus.REFUSED)
    empty_content(0, now=NOW)
    assert empty_content(0, now=NOW + 10 * SECOND) == {"call": 0, "decision": 0}
    assert Call.objects.get().content_emptied_at == NOW


@pytest.mark.parametrize("retention", [True, "7", -1, 99999999999])
def test_a_wrong_retention_empties_nothing_and_raises(retention, world):
    call = filled(world, CallStatus.REFUSED)
    with pytest.raises(InvalidRetention):
        empty_content(retention, now=NOW)
    assert Call.objects.get(pk=call.pk).evidence == "e"


@pytest.mark.parametrize(
    "value",
    [None, True, "7", -1, 99999999999],
    ids=["none", "boolean", "text", "negative", "too-large"],
)
def test_the_command_ends_with_an_error_naming_the_setting_and_empties_nothing(
    value, world, settings
):
    settings.RESTSTROKE_CONTENT_RETENTION_DAYS = value
    call = filled(world, CallStatus.REFUSED)
    with pytest.raises(CommandError, match="RESTSTROKE_CONTENT_RETENTION_DAYS"):
        call_command("empty_content", stdout=StringIO())
    assert Call.objects.get(pk=call.pk).evidence == "e"


def test_the_command_with_the_setting_unset_ends_with_an_error(world):
    call = filled(world, CallStatus.REFUSED)
    with pytest.raises(
        CommandError, match="RESTSTROKE_CONTENT_RETENTION_DAYS is required"
    ):
        call_command("empty_content", stdout=StringIO())
    assert Call.objects.get(pk=call.pk).evidence == "e"


def test_the_command_empties_and_writes_the_counts(world, settings):
    settings.RESTSTROKE_CONTENT_RETENTION_DAYS = 0
    filled(world, CallStatus.REFUSED)
    out = StringIO()
    call_command("empty_content", stdout=out)
    assert out.getvalue().strip() == "Emptied content: call: 1, decision: 1"
    assert Call.objects.get().content_emptied_at is not None


def stop_on_second_batch(monkeypatch):
    """Make the second batch of a run raise after its updates, so that it rolls back."""
    opened = []

    @contextmanager
    def atomic():
        opened.append(1)
        with transaction.atomic():
            yield
            if len(opened) == 2:
                raise RuntimeError("stopped")

    monkeypatch.setattr(emptying, "transaction", SimpleNamespace(atomic=atomic))


def test_a_run_that_stops_part_way_marks_no_call_that_keeps_its_content(
    world, monkeypatch
):
    for _ in range(3):
        filled(world, CallStatus.REFUSED)
    monkeypatch.setattr(emptying, "BATCH_SIZE", 1)
    stop_on_second_batch(monkeypatch)
    counts = {}
    with pytest.raises(RuntimeError):
        empty_content(0, now=NOW, counts=counts)

    assert counts == {"call": 1, "decision": 1}
    for call in Call.objects.all():
        marked = call.content_emptied_at is not None
        assert (call.evidence == "") == marked
        assert (Decision.objects.get(call=call).reason == "") == marked
    assert Call.objects.filter(content_emptied_at__isnull=False).count() == 1

    monkeypatch.undo()
    assert empty_content(0, now=NOW)["call"] == 2
    assert Call.objects.filter(content_emptied_at__isnull=True).count() == 0


def test_a_call_that_another_write_holds_stays_when_that_write_adds_an_entry(
    world, transactional_db
):
    call = filled(world, CallStatus.REFUSED)
    holding, go_on = threading.Event(), threading.Event()

    def write_on_the_call():
        with transaction.atomic():
            Call.objects.select_for_update().get(pk=call.pk)
            holding.set()
            go_on.wait(timeout=5)
            entry(call, NOW, CallStatus.REFUSED)

    writer = start_threads(write_on_the_call)
    assert holding.wait(timeout=5)
    during = empty_content(0, now=NOW)
    go_on.set()
    writer.join()
    after = empty_content(0, now=NOW)

    assert (during["call"], after["call"]) == (0, 0)
    assert Call.objects.get(pk=call.pk).evidence == "e"
    assert pks(Call) == {call.pk}
