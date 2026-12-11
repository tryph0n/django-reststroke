"""The stop of an agent from the inbox: the flag only, and the record (#468)."""

import pytest
from agents import make_agent
from arrival_requests import arrived_call
from django.db import DatabaseError, transaction
from race_threads import a_connection_waits_for_a_lock, start_threads
from requesters import make_requester
from tools import person, search_tool

from reststroke.agent_entries import stop_agent
from reststroke.models import Agent, AgentStateEntry, AgentToolRight, AuditEntry
from reststroke.statuses import AGENT_DISABLED, CallStatus

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def stopper():
    return person("stopper")


@pytest.fixture
def waiting():
    """An agent with a requester, and a call of the agent that waits."""
    tool = search_tool()
    agent = make_agent()
    agent.requesters.add(make_requester(tool))
    AgentToolRight.objects.create(agent=agent, tool=tool)
    return agent, arrived_call()


def refusal_codes(call):
    return list(
        AuditEntry.objects.filter(call=call)
        .exclude(reason_code="")
        .values_list("reason_code", flat=True)
    )


def test_the_stop_writes_only_the_flag_and_the_record_of_who_stopped(stopper, waiting):
    agent, _ = waiting
    read_before_the_key = Agent.objects.get(pk=agent.pk)
    Agent.objects.get(pk=agent.pk).make_key()
    stored_hash = Agent.objects.get(pk=agent.pk).key_hash

    stop_agent(read_before_the_key, stopper)

    stopped = Agent.objects.get(pk=agent.pk)
    assert (stopped.is_active, stopped.key_hash) == (False, stored_hash)
    assert stored_hash != read_before_the_key.key_hash
    [entry] = AgentStateEntry.objects.all()
    assert (entry.agent, entry.agent_name, entry.is_active, entry.actor) == (
        agent,
        "assistant",
        False,
        stopper,
    )


def test_an_error_during_the_stop_leaves_the_agent_active_and_its_calls_open(
    stopper, waiting, monkeypatch
):
    agent, call = waiting

    def fail(**fields):
        raise DatabaseError("record refused")

    monkeypatch.setattr(AgentStateEntry.objects, "create", fail)
    with pytest.raises(DatabaseError):
        stop_agent(Agent.objects.get(pk=agent.pk), stopper)

    agent.refresh_from_db()
    call.refresh_from_db()
    assert agent.is_active
    assert call.status == CallStatus.PENDING
    assert refusal_codes(call) == []


def test_two_stops_at_the_same_time_write_one_record_and_refuse_the_call_once(
    waiting,
):
    agent, call = waiting
    first, second = person("first"), person("second")

    def stop(who):
        return lambda: stop_agent(Agent.objects.get(pk=agent.pk), who)

    with transaction.atomic():
        Agent.objects.select_for_update().get(pk=agent.pk)
        workers = start_threads(stop(first), stop(second))
        assert a_connection_waits_for_a_lock(connections_waiting=2)
    workers.join()

    assert AgentStateEntry.objects.count() == 1
    assert refusal_codes(call) == [AGENT_DISABLED]
