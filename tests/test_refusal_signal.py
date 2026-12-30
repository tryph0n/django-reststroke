import threading
from datetime import timedelta
from io import StringIO
from types import SimpleNamespace

import pytest
from arrival_requests import (
    arrival_answer,
    arrival_body,
    change_field,
    post_arrival,
    post_forward,
)
from django.core.management import call_command
from django.db import transaction
from django.utils import timezone
from race_threads import start_threads
from requesters import make_known
from rules import rule_in_force
from tools import person, search_tool

from reststroke import signals
from reststroke.calls import outcomes
from reststroke.calls.decisions import decide
from reststroke.calls.expiries import expire_calls
from reststroke.models import Call, Decision, Rule
from reststroke.signals import call_refused
from reststroke.statuses import CallStatus
from reststroke.utils.codes import DEADLINE_PASSED

pytestmark = pytest.mark.django_db


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    return make_known(tool)


@pytest.fixture
def received():
    """Record the values of each ``call_refused`` that a receiver gets."""
    got = []

    def receiver(sender, **values):
        got.append({"sender": sender, **values})

    call_refused.connect(receiver, weak=False)
    yield got
    call_refused.disconnect(receiver)


@pytest.fixture
def commit(django_capture_on_commit_callbacks):
    """Run each callback of a commit that the block of the test makes."""
    return lambda: django_capture_on_commit_callbacks(execute=True)


def late_call(client=None, **changes):
    """Return a waiting call whose deadline has passed."""
    call = Call.objects.get(pk=arrival_answer(client, **changes)["call"])
    change_field(call, deadline=timezone.now() - timedelta(seconds=1))
    return call


def test_the_expiry_sends_the_signal_once_after_the_commit_with_no_argument_value(
    gate, known, received, django_capture_on_commit_callbacks
):
    body = arrival_body(
        arguments={"query": "text-argument-7f3a"},
        requester_message="text-message-7f3a",
        justification="text-justification-7f3a",
        evidence="text-evidence-7f3a",
    )
    call = Call.objects.get(pk=post_arrival(gate, **body).json()["call"])
    change_field(call, deadline=timezone.now() - timedelta(seconds=1))

    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        assert expire_calls() == 1
    assert received == []
    for callback in callbacks:
        callback()

    assert received == [
        {
            "sender": Call,
            "signal": call_refused,
            "call_id": str(call.pk),
            "server": "docs",
            "tool": "search",
            "code": DEADLINE_PASSED,
        }
    ]
    with django_capture_on_commit_callbacks(execute=True):
        assert expire_calls() == 0
    assert len(received) == 1


def test_an_expiry_in_a_transaction_that_rolls_back_sends_nothing(
    known, received, commit
):
    call = late_call()

    with commit(), pytest.raises(RuntimeError, match="stop"), transaction.atomic():
        expire_calls()
        raise RuntimeError("stop")

    assert received == []
    assert Call.objects.get(pk=call.pk).status == CallStatus.PENDING


def test_the_setting_false_turns_the_signal_off_and_the_call_still_expires(
    known, settings, received, commit
):
    settings.RESTSTROKE_REFUSAL_SIGNAL = False
    call = late_call()

    with commit():
        assert expire_calls() == 1

    assert received == []
    assert Call.objects.get(pk=call.pk).status == CallStatus.EXPIRED


def test_a_call_that_a_person_refused_before_the_run_gets_no_signal_from_the_expiry(
    known, tool, received, commit
):
    decider = person("decider", tool)
    call = late_call()
    decide(
        call,
        decider,
        Decision.Outcome.REFUSED,
        fingerprint=call.fingerprint,
        reason_code="not_requested",
    )

    with commit():
        assert expire_calls() == 0

    assert received == []


@pytest.mark.django_db(transaction=True)
def test_two_runs_at_the_same_time_send_one_signal(known, received, monkeypatch):
    call = late_call()
    inside = threading.Event()
    go_on = threading.Event()
    released = []
    original = signals.send_call_refused

    def hold_the_lock(held, code):
        original(held, code)
        if threading.current_thread() is not threading.main_thread():
            inside.set()
            released.append(go_on.wait(timeout=5))

    monkeypatch.setattr(signals, "send_call_refused", hold_the_lock)

    workers = start_threads(expire_calls)
    assert inside.wait(timeout=5)
    while_held = expire_calls()
    go_on.set()
    (in_worker,) = workers.join()

    assert (released, while_held, in_worker) == ([True], 0, 1)
    assert [got["call_id"] for got in received] == [str(call.pk)]


def test_a_receiver_that_raises_stops_neither_the_other_receivers_nor_the_run(
    known, tool, received, commit, monkeypatch
):
    def failing(sender, **values):
        raise RuntimeError("receiver failed")

    call_refused.connect(failing, weak=False)
    late = late_call()
    rule_in_force(tool, Rule.Effect.ACCEPT)
    forwarded = Call.objects.get(pk=arrival_answer()["call"])
    assert post_forward(forwarded.pk).json()["answer"] == "yes"
    forwarded_at = forwarded.audit_entries.get(
        new_status=CallStatus.FORWARDED
    ).created_at
    after_delay = forwarded_at + timedelta(hours=2)
    monkeypatch.setattr(outcomes, "timezone", SimpleNamespace(now=lambda: after_delay))
    out = StringIO()
    try:
        with commit():
            call_command("expire_calls", stdout=out)
    finally:
        call_refused.disconnect(failing)

    assert out.getvalue() == "Expired calls: 1, unknown outcomes: 1, reminders: 0\n"
    assert Call.objects.get(pk=late.pk).status == CallStatus.EXPIRED
    assert Call.objects.get(pk=forwarded.pk).outcome == "unknown"
    assert [got["call_id"] for got in received] == [str(late.pk)]
