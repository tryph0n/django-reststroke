"""People, agents and tools for the demo tests.

A copy of what the demo tests use of ``tests/tools.py``, ``tests/agents.py``,
``tests/declarations.py`` and ``tests/requesters.py``: the demo tests do not
import a file of ``tests/``, because they leave this repository with the demo.
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from reststroke.models import (
    Agent,
    AgentToolRight,
    CallRight,
    DecisionRight,
    Tool,
)
from reststroke.utils.keys import key_hash

OPEN = {name: {"type": "any", "required": False} for name in ("q", "query", "limit")}


def agent_key(name):
    """Return the key that ``make_agent`` gives the agent ``name`` by default."""
    return f"key-of-{name}"


def make_agent(name="assistant"):
    """Create the agent ``name``; reststroke keeps only the hash of its key."""
    return Agent.objects.create(name=name, key_hash=key_hash(agent_key(name)))


def search_tool():
    """Create the reviewed tool ``search`` of the server ``docs``, with open arguments."""
    tool = Tool(server="docs", name="search", sends_data_out=False, arguments=OPEN)
    tool.reviewed_fingerprint = tool.definition_fingerprint()
    tool.save()
    return tool


def person(name, tool=None, groups=(), **fields):
    """Create a user; with ``tool``, the user gets the right to decide its calls."""
    user = get_user_model().objects.create_user(name, **fields)
    if groups:
        user.groups.add(*groups)
    if tool is not None:
        group = Group.objects.create(name=f"{user.get_username()}-group")
        DecisionRight.objects.create(tool=tool, group=group, level=0)
        user.groups.add(group)
    return user


def superuser(name, **fields):
    """Create a staff user with every permission, as the manager does."""
    return person(name, is_staff=True, is_superuser=True, **fields)


def make_known(tool):
    """Create the agent and the requester that the gate knows; return the requester.

    The agent may use ``tool`` and the requester may make calls to it.
    """
    agent = make_agent()
    AgentToolRight.objects.create(agent=agent, tool=tool)
    group = Group.objects.create(name="callers")
    CallRight.objects.create(tool=tool, group=group)
    return person("requester", groups=[group])
