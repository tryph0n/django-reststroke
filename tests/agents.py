from billing.management.commands.seed_demo import AGENT_KEY as DEMO_AGENT_KEY

from reststroke.models import Agent
from reststroke.utils.keys import key_hash

__all__ = ["DEMO_AGENT_KEY", "agent_key", "make_agent"]


def agent_key(name):
    """Return the key that ``make_agent`` gives the agent ``name`` by default."""
    return f"key-of-{name}"


def make_agent(name="assistant", key=None, **fields):
    """Create the agent ``name``; reststroke keeps only the hash of its key."""
    key = agent_key(name) if key is None else key
    return Agent.objects.create(name=name, key_hash=key_hash(key), **fields)
