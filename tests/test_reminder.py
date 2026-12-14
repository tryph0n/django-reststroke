import threading
from datetime import timedelta
from io import StringIO
from types import SimpleNamespace

import pytest
from arrival_requests import (
    arrival_answer,
    arrival_body,
    change_arguments,
    change_field,
    post_arrival,
    post_forward,
)
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import transaction
from django.utils import timezone
from race_threads import start_threads
from requesters import make_known
from rules import rule_in_force
from tools import person, search_tool

from reststroke.calls import expiries, outcomes
from reststroke.calls.decisions import decide
from reststroke.calls.expiries import (
    MAX_REMINDER_SECONDS,
    reminder_seconds,
    send_reminders,
)
from reststroke.models import Call, Decision, Rule
from reststroke.signals import call_deadline_near
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    return make_known(tool)


@pytest.fixture
def received():
    """Record the values of each ``call_deadline_near`` that a receiver gets."""
    got = []

    def receiver(sender, **values):
        got.append({"sender": sender, **values})

    call_deadline_near.connect(receiver, weak=False)
    yield got
    call_deadline_near.disconnect(receiver)


@pytest.fixture
def commit(django_capture_on_commit_callbacks):
    """Run each callback of a commit that the block of the test makes."""
    return lambda: django_capture_on_commit_callbacks(execute=True)


def arrive(**changes):
    return Call.objects.get(pk=arrival_answer(**changes)["call"])


def place(call, passed, left):
    """Move the call to ``passed`` seconds after its arrival, ``left`` before its deadline."""
    now = timezone.now()
    change_field(
        call,
        created_at=now - timedelta(seconds=passed),
        deadline=now + timedelta(seconds=left),
    )


def due_call():
    """Return a waiting call whose reminder time has come, with the unset setting."""
    call = arrive()
    place(call, passed=600, left=400)
    return call


def run_command():
    out = StringIO()
    call_command("expire_calls", stdout=out)
    return out.getvalue()


@pytest.mark.parametrize(
    ("seconds", "passed", "left", "sent"),
    [
        (None, 510, 490, 1),
        (None, 490, 510, 0),
        (None, 1010, -10, 0),
        (100, 910, 90, 1),
        (100, 890, 110, 0),
        (100, 10, 90, 0),
        (100, 11, 90, 1),
        (0, 990, 10, 0),
    ],
    ids=[
        "unset: half of the waiting time has passed",
        "unset: half of the waiting time has not passed",
        "unset: past the deadline",
        "set: the time left is at most the value",
        "set: the time left is more than the value",
        "set: the waiting time is the value",
        "set: the waiting time is one second more than the value",
        "set: the value 0",
    ],
)
def test_a_waiting_call_gets_a_reminder_only_when_its_reminder_time_has_come(
    known, settings, received, commit, seconds, passed, left, sent
):
    if seconds is not None:
        settings.RESTSTROKE_REMINDER_SECONDS = seconds
    call = arrive()
    place(call, passed, left)

    with commit():
        count = send_reminders()

    assert count == sent
    assert len(received) == sent
    call.refresh_from_db()
    assert (call.reminded_at is not None) == bool(sent)


def test_the_reminder_goes_once_after_the_commit_with_no_argument_value(
    gate, known, received, django_capture_on_commit_callbacks
):
    body = arrival_body(
        requester_message="text-message-7f3a",
        justification="text-justification-7f3a",
        evidence="text-evidence-7f3a",
    )
    call = Call.objects.get(pk=post_arrival(gate, **body).json()["call"])
    place(call, passed=600, left=400)
    call.refresh_from_db()

    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        assert send_reminders() == 1
    assert received == []
    for callback in callbacks:
        callback()

    assert received == [
        {
            "sender": Call,
            "signal": call_deadline_near,
            "call_id": str(call.pk),
            "server": "docs",
            "tool": "search",
            "deadline": call.deadline,
        }
    ]
    with django_capture_on_commit_callbacks(execute=True):
        assert send_reminders() == 0
    assert len(received) == 1


def test_a_reminder_in_a_transaction_that_rolls_back_is_not_sent_and_not_marked(
    known, received, commit
):
    call = due_call()

    with commit(), pytest.raises(RuntimeError, match="stop"), transaction.atomic():
        send_reminders()
        raise RuntimeError("stop")

    assert received == []
    call.refresh_from_db()
    assert call.reminded_at is None


def test_a_call_that_a_person_decided_gets_no_reminder(known, tool, received, commit):
    decider = person("decider", tool)
    call = due_call()
    decide(call, decider, Decision.Outcome.REFUSED, fingerprint=call.fingerprint)

    with commit():
        assert send_reminders() == 0

    assert received == []


def test_a_call_whose_tool_was_removed_gets_no_reminder(known, received, commit):
    call = due_call()
    Call.objects.filter(pk=call.pk).update(tool=None)

    with commit():
        assert send_reminders() == 0

    assert received == []


def test_a_call_that_waits_again_after_a_change_gets_no_reminder(
    gate, known, tool, settings, received, commit
):
    settings.RESTSTROKE_DEADLINE_SECONDS = 100
    settings.RESTSTROKE_REMINDER_SECONDS = 60
    person("decider", tool)
    rule_in_force(tool, Rule.Effect.ACCEPT)
    call = arrive(client=gate)
    change_arguments(call)
    Call.objects.filter(pk=call.pk).update(
        created_at=timezone.now() - timedelta(seconds=50)
    )
    post_forward(call.pk, gate)
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert call.deadline - timezone.now() < timedelta(seconds=60)

    with commit():
        assert send_reminders() == 0

    assert received == []


def test_a_call_that_got_its_reminder_is_accepted_with_the_fingerprint_seen(
    known, tool, received, commit
):
    decider = person("decider", tool)
    call = due_call()
    seen = call.fingerprint
    with commit():
        assert send_reminders() == 1

    decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=seen)

    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED
    assert call.reminded_at is not None


@pytest.mark.django_db(transaction=True)
def test_two_runs_at_the_same_time_send_one_reminder(known, received, monkeypatch):
    call = due_call()
    inside = threading.Event()
    go_on = threading.Event()
    released = []
    original = expiries.send_call_deadline_near

    def hold_the_lock(held):
        original(held)
        if threading.current_thread() is not threading.main_thread():
            inside.set()
            released.append(go_on.wait(timeout=5))

    monkeypatch.setattr(expiries, "send_call_deadline_near", hold_the_lock)

    workers = start_threads(send_reminders)
    assert inside.wait(timeout=5)
    while_held = send_reminders()
    go_on.set()
    (in_worker,) = workers.join()

    assert (released, while_held, in_worker) == ([True], 0, 1)
    assert [got["call_id"] for got in received] == [str(call.pk)]


@pytest.mark.django_db(transaction=True)
def test_a_run_that_meets_a_call_held_by_a_decision_sends_none_and_the_next_sends_it(
    known, received
):
    call = due_call()
    holding = threading.Event()
    go_on = threading.Event()

    def hold_like_a_decision():
        with transaction.atomic():
            Call.objects.select_for_update().get(pk=call.pk)
            holding.set()
            return go_on.wait(timeout=5)

    workers = start_threads(hold_like_a_decision)
    assert holding.wait(timeout=5)
    while_held = send_reminders()
    go_on.set()
    (released,) = workers.join()
    after = send_reminders()

    assert (released, while_held, after) == (True, 0, 1)
    assert [got["call_id"] for got in received] == [str(call.pk)]


def test_a_receiver_that_raises_stops_neither_the_other_receivers_nor_the_run(
    known, received, commit
):
    def failing(sender, **values):
        raise RuntimeError("receiver failed")

    call_deadline_near.connect(failing, weak=False)
    try:
        with commit():
            output = run_command_after_expiry()
    finally:
        call_deadline_near.disconnect(failing)

    assert output == "Expired calls: 1, unknown outcomes: 0, reminders: 1\n"
    assert len(received) == 1


def run_command_after_expiry():
    """Run the command with one expired call and one call to remind."""
    due_call()
    late = arrive()
    place(late, passed=100, left=-1)
    output = run_command()
    assert Call.objects.get(pk=late.pk).status == CallStatus.EXPIRED
    return output


BAD_SETTING_VALUES = ["3600", None, True, -1, float("nan"), MAX_REMINDER_SECONDS + 1]
BAD_SETTING_IDS = [
    "text",
    "none",
    "boolean",
    "below 0",
    "not a number",
    "above the limit",
]


@pytest.mark.parametrize("value", BAD_SETTING_VALUES, ids=BAD_SETTING_IDS)
def test_a_bad_setting_value_is_refused(settings, value):
    settings.RESTSTROKE_REMINDER_SECONDS = value

    with pytest.raises(ImproperlyConfigured, match="RESTSTROKE_REMINDER_SECONDS"):
        reminder_seconds()


def test_a_failed_reminder_pass_holds_back_no_expiry_and_no_outcome(
    known, tool, settings, received, monkeypatch
):
    settings.RESTSTROKE_REMINDER_SECONDS = "3600"
    out = StringIO()
    late = arrive()
    place(late, passed=100, left=-1)
    rule_in_force(tool, Rule.Effect.ACCEPT)
    forwarded = arrive()
    assert post_forward(forwarded.pk).json()["answer"] == "yes"
    forwarded_at = forwarded.audit_entries.get(
        new_status=CallStatus.FORWARDED
    ).created_at
    after_delay = forwarded_at + timedelta(hours=2)
    monkeypatch.setattr(outcomes, "timezone", SimpleNamespace(now=lambda: after_delay))

    with pytest.raises(CommandError, match="RESTSTROKE_REMINDER_SECONDS"):
        call_command("expire_calls", stdout=out)

    assert out.getvalue() == "Expired calls: 1, unknown outcomes: 1, reminders: 0\n"
    assert Call.objects.get(pk=late.pk).status == CallStatus.EXPIRED
    assert Call.objects.get(pk=forwarded.pk).outcome == "unknown"
    assert received == []


def test_the_largest_setting_value_is_accepted(known, settings):
    settings.RESTSTROKE_REMINDER_SECONDS = MAX_REMINDER_SECONDS
    due_call()

    assert send_reminders() == 0
