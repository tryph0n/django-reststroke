"""The stop of an agent from the inbox: the flag only, and the record (#468)."""

import pytest
from agents import make_agent
from requesters import make_requester
from tools import person, search_tool

from reststroke.agent_entries import stop_agent
from reststroke.models import Agent, AgentStateEntry, AgentToolRight

pytestmark = pytest.mark.django_db


@pytest.fixture
def stopper():
    return person("stopper")


@pytest.fixture
def waiting():
    """An agent with a requester and a right on a tool."""
    tool = search_tool()
    agent = make_agent()
    agent.requesters.add(make_requester(tool))
    AgentToolRight.objects.create(agent=agent, tool=tool)
    return agent


def test_the_stop_writes_only_the_flag_and_the_record_of_who_stopped(stopper, waiting):
    agent = waiting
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
