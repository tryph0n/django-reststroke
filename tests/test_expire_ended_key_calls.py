"""The scheduled command refuses the open calls of an agent whose key ended (#729)."""

import threading
from datetime import date
from io import StringIO

import pytest
from agents import agent_key, make_agent
from arrival_requests import arrived_call, get_answer
from django.core.management import call_command
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from race_threads import start_threads
from requesters import make_known
from tools import person, search_tool

from reststroke.calls.decisions import DecisionRefused, decide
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
    fingerprint = call.compute_fingerprint()
    decisions = call.decisions.count()
    end_the_key(YESTERDAY)

    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        run_command()
    assert received == []
    for callback in callbacks:
        callback()

    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED
    assert call.decisions.count() == decisions
    entry = call.audit_entries.order_by("pk").last()
    assert (entry.actor, entry.old_status, entry.new_status, entry.reason_code) == (
        None,
        state,
        CallStatus.REFUSED,
        ENDED,
    )
    assert entry.fingerprint == fingerprint
    assert get_answer(call.pk).json() == {
        "call": str(call.pk),
        "answer": "no",
        "reason": ENDED,
    }
    assert received == [f"{call.pk}:{ENDED}"]


def test_a_pass_leaves_every_call_that_the_key_end_does_not_concern_and_a_second_pass_changes_nothing(
    tool, clock, received, django_capture_on_commit_callbacks
):
    make_agent("ended")
    AgentToolRight.objects.create(agent=Agent.objects.get(name="ended"), tool=tool)
    key = agent_key("ended")
    other_agents_call = arrived_call()
    ended_call = arrived_call(agent_key=key)
    for state in (CallStatus.FORWARDED, CallStatus.REFUSED, CallStatus.EXPIRED):
        Call.objects.filter(pk=arrived_call(agent_key=key).pk).update(status=state)

    def snapshot():
        return {
            call.pk: (call.status, call.audit_entries.count())
            for call in Call.objects.exclude(pk=ended_call.pk)
        }

    before = snapshot()
    for day in (TODAY, TOMORROW, None):
        Agent.objects.filter(name="ended").update(key_end_date=day)
        with django_capture_on_commit_callbacks(execute=True):
            assert refuse_ended_key_calls() == 0
    Agent.objects.filter(name="ended").update(key_end_date=YESTERDAY)

    with django_capture_on_commit_callbacks(execute=True):
        assert refuse_ended_key_calls() == 1
        assert refuse_ended_key_calls() == 0

    assert snapshot() == before
    assert Call.objects.get(pk=other_agents_call.pk).status == CallStatus.PENDING
    assert Call.objects.get(pk=ended_call.pk).status == CallStatus.REFUSED
    assert received == [f"{ended_call.pk}:{ENDED}"]


@pytest.mark.parametrize("later", [TOMORROW, None], ids=["later-day", "cleared"])
def test_a_refused_call_stays_refused_when_the_end_date_moves_and_cannot_be_accepted(
    tool, clock, later
):
    call = arrived_call()
    end_the_key(YESTERDAY)
    refuse_ended_key_calls()
    agent = Agent.objects.get(name="assistant")

    agent.key_end_date = later
    agent.save()
    assert refuse_ended_key_calls() == 0

    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED
    with pytest.raises(DecisionRefused) as refused:
        decide(
            call,
            person("late-decider", tool),
            Decision.Outcome.ACCEPTED,
            fingerprint=call.fingerprint,
        )
    assert refused.value.reason_code == "already_decided"


def test_the_pass_locks_the_calls_and_never_the_agent_row(tool, clock):
    arrived_call()
    end_the_key(YESTERDAY)

    with CaptureQueriesContext(connection) as queries:
        refuse_ended_key_calls()

    selects = [q["sql"] for q in queries if "FOR UPDATE" in q["sql"]]
    assert len(selects) == 1
    assert 'FOR UPDATE OF "reststroke_call" SKIP LOCKED' in selects[0]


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
