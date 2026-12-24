"""The scheduled command refuses the open calls of an agent whose key ended (#729)."""

import re
import threading
from datetime import date
from io import StringIO

import pytest
from agents import agent_key, make_agent
from arrival_requests import arrived_call, change_arguments, check_refused_for_good
from clocks import paris
from django.core.management import call_command
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from race_threads import start_threads
from requesters import make_known
from tools import person, search_tool

from reststroke.calls.decisions import decide
from reststroke.calls.expiries import refuse_ended_key_calls
from reststroke.models import Agent, AgentToolRight, Call, Decision
from reststroke.signals import call_refused
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

ENDED = "agent_key_ended"
YESTERDAY = date(2026, 6, 9)
TODAY = date(2026, 6, 10)
TOMORROW = date(2026, 6, 11)


@pytest.fixture
def tool():
    tool = search_tool()
    make_known(tool)
    return tool


@pytest.fixture
def received():
    got = []

    def receiver(sender, **values):
        got.append(values["call_id"] + ":" + values["code"])

    call_refused.connect(receiver, weak=False)
    yield got
    call_refused.disconnect(receiver)


def accepted_call(tool, **changes):
    call = arrived_call(**changes)
    decide(
        call,
        person(f"decider-{call.pk}", tool),
        Decision.Outcome.ACCEPTED,
        fingerprint=call.fingerprint,
    )
    call.refresh_from_db()
    return call


def end_the_key(day):
    Agent.objects.filter(name="assistant").update(key_end_date=day)


def run_command():
    out = StringIO()
    call_command("expire_calls", stdout=out)
    return out.getvalue()


@pytest.mark.parametrize("state", ["pending", "accepted"])
def test_the_command_refuses_an_open_call_of_an_ended_key_with_no_request_of_the_gate(
    tool, clock, received, django_capture_on_commit_callbacks, state
):
    call = accepted_call(tool) if state == "accepted" else arrived_call()
    call = change_arguments(call)
    fingerprint = call.compute_fingerprint()
    assert fingerprint != call.fingerprint
    decisions = call.decisions.count()
    end_the_key(YESTERDAY)

    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        run_command()
    assert received == []
    for callback in callbacks:
        callback()

    call = Call.objects.get(pk=call.pk)
    assert call.decisions.count() == decisions
    entry = call.audit_entries.order_by("pk").last()
    assert entry.fingerprint == fingerprint
    assert received == [f"{call.pk}:{ENDED}"]
    check_refused_for_good(call, person("late-decider", tool), state, ENDED, ENDED)


def test_a_call_past_its_deadline_and_its_end_day_gets_the_end_code_and_the_line_counts_no_expiry(
    tool, clock
):
    call = arrived_call()
    Call.objects.filter(pk=call.pk).update(deadline=paris(10, 11))
    end_the_key(YESTERDAY)

    output = run_command()

    assert output == "Expired calls: 0, unknown outcomes: 0, reminders: 0\n"
    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED
    assert call.audit_entries.get(new_status=CallStatus.REFUSED).reason_code == ENDED


@pytest.mark.parametrize(
    ("moment", "refused"),
    [(paris(9, 23, 59, 59), 0), (paris(10, 0, 0, 30), 1)],
    ids=["on-the-end-day", "the-day-after"],
)
def test_the_end_day_in_the_time_zone_is_included_and_the_next_day_refuses(
    tool, clock, moment, refused
):
    call = arrived_call()
    Agent.objects.filter(name="assistant").update(key_end_date=date(2026, 6, 9))
    clock(moment)

    assert refuse_ended_key_calls() == refused

    expected = CallStatus.REFUSED if refused else CallStatus.PENDING
    assert Call.objects.get(pk=call.pk).status == expected


def test_a_pass_leaves_an_open_call_of_an_agent_with_no_end_date(
    tool, clock, received, django_capture_on_commit_callbacks
):
    call = arrived_call()
    end_the_key(None)
    entries = call.audit_entries.count()

    with django_capture_on_commit_callbacks(execute=True):
        assert refuse_ended_key_calls() == 0

    call.refresh_from_db()
    assert (call.status, call.audit_entries.count(), received) == (
        CallStatus.PENDING,
        entries,
        [],
    )


def test_a_pass_refuses_only_the_open_calls_of_the_ended_agent(
    tool, clock, received, django_capture_on_commit_callbacks
):
    make_agent("ended")
    AgentToolRight.objects.create(agent=Agent.objects.get(name="ended"), tool=tool)
    key = agent_key("ended")
    other_agents_call = arrived_call()
    ended_call = arrived_call(agent_key=key)
    for state in (CallStatus.FORWARDED, CallStatus.REFUSED, CallStatus.EXPIRED):
        Call.objects.filter(pk=arrived_call(agent_key=key).pk).update(status=state)
    Agent.objects.filter(name="ended").update(key_end_date=YESTERDAY)
    before = {
        call.pk: (call.status, call.audit_entries.count())
        for call in Call.objects.exclude(pk=ended_call.pk)
    }

    with django_capture_on_commit_callbacks(execute=True):
        assert refuse_ended_key_calls() == 1

    after = {
        call.pk: (call.status, call.audit_entries.count())
        for call in Call.objects.exclude(pk=ended_call.pk)
    }
    assert after == before
    assert Call.objects.get(pk=other_agents_call.pk).status == CallStatus.PENDING
    assert Call.objects.get(pk=ended_call.pk).status == CallStatus.REFUSED
    assert received == [f"{ended_call.pk}:{ENDED}"]


def test_a_second_pass_changes_nothing_and_sends_no_signal(
    tool, clock, received, django_capture_on_commit_callbacks
):
    call = arrived_call()
    end_the_key(YESTERDAY)
    with django_capture_on_commit_callbacks(execute=True):
        refuse_ended_key_calls()
    entries = call.audit_entries.count()
    received.clear()

    with django_capture_on_commit_callbacks(execute=True):
        assert refuse_ended_key_calls() == 0

    assert (call.audit_entries.count(), received) == (entries, [])


def test_a_refused_call_stays_refused_when_the_end_date_moves_later(tool, clock):
    call = arrived_call()
    end_the_key(YESTERDAY)
    refuse_ended_key_calls()

    agent = Agent.objects.get(name="assistant")
    agent.key_end_date = TOMORROW
    agent.save()
    assert refuse_ended_key_calls() == 0

    check_refused_for_good(call, person("late-decider", tool), "pending", ENDED, ENDED)


def test_the_pass_locks_the_calls_then_the_requester_rows_and_no_agent_row(tool, clock):
    arrived_call()
    end_the_key(YESTERDAY)

    with CaptureQueriesContext(connection) as queries:
        refuse_ended_key_calls()

    locks = [
        q["sql"].split(" FOR ", 1)[1]
        for q in queries
        if re.search(r" FOR (NO KEY )?UPDATE| FOR (KEY )?SHARE", q["sql"])
    ]
    assert len(locks) == 2
    assert 'OF "reststroke_call"' in locks[0]
    assert locks[1].startswith("KEY SHARE SKIP LOCKED")
    assert not any("reststroke_agent" in lock for lock in locks)


@pytest.mark.django_db(transaction=True)
def test_a_call_that_another_transaction_holds_is_skipped_and_refused_by_a_later_pass(
    tool, clock
):
    call = arrived_call()
    end_the_key(YESTERDAY)
    inside = threading.Event()
    go_on = threading.Event()

    def hold_the_call():
        with transaction.atomic():
            Call.objects.select_for_update().get(pk=call.pk)
            inside.set()
            return go_on.wait(timeout=5)

    workers = start_threads(hold_the_call)
    assert inside.wait(timeout=5)
    while_held = refuse_ended_key_calls()
    status_while_held = Call.objects.get(pk=call.pk).status
    go_on.set()
    (released,) = workers.join()

    assert (released, while_held, status_while_held) == (True, 0, CallStatus.PENDING)
    assert refuse_ended_key_calls() == 1
    assert Call.objects.get(pk=call.pk).status == CallStatus.REFUSED
