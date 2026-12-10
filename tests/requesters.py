"""A requester with the right to make calls, for the tests of the rules."""

from agents import make_agent
from django.contrib.auth.models import Group
from tools import person

from reststroke.models import AgentToolRight, CallRight


def make_requester(tool, name="requester"):
    """Create a user with the right to make calls to the tool, and return it."""
    group, _ = Group.objects.get_or_create(name="callers")
    CallRight.objects.get_or_create(tool=tool, group=group)
    return person(name, groups=[group])


def make_known(tool, agent_right=True, call_right=True):
    """Create the agent and the requester that the gate knows, and return the requester.

    ``call_right`` gives the requester the right to make calls to ``tool``;
    ``agent_right`` gives the agent the right to use it.
    """
    agent = make_agent()
    if agent_right:
        AgentToolRight.objects.create(agent=agent, tool=tool)
    if call_right:
        return make_requester(tool)
    return person("requester")
