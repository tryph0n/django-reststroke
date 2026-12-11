"""Save an agent and record its stop or restart (#471).

The change form of an agent in the admin saves through ``save_agent()``, and the
stop from the inbox (#468) through ``stop_agent()``, so the two write the same
record.
"""

from collections.abc import Sequence

from django.contrib.auth.models import AbstractBaseUser
from django.db import transaction

from reststroke.models import Agent, AgentStateEntry


def save_agent(
    agent: Agent,
    actor: AbstractBaseUser,
    update_fields: Sequence[str] | None = None,
) -> None:
    """Save the agent, and record a stop or a restart when the flag changes.

    The stored flag is read under a lock on the row, in the transaction of the
    save: two persons who stop the same agent at the same time read it one
    after the other, so only the first one changes it and writes a record. The
    form cannot tell, because it compares with a read of the row that takes no
    lock, so two saves at the same time would both see a change.
    The record and the refusal of the open calls (``Agent.save()``) are in the
    same transaction, so a failed record cancels the stop. A new agent has no
    stored row and writes no record.

    Args:
        agent: The agent to save.
        actor: The person who saves it, named in the record.
        update_fields: The fields to write, as ``Agent.save()`` takes them; None
            writes them all.
    """
    with transaction.atomic():
        stored = None
        if agent.pk is not None:
            stored = (
                Agent.objects.select_for_update()
                .filter(pk=agent.pk)
                .values_list("is_active", flat=True)
                .first()
            )
        agent.save(update_fields=update_fields)
        if stored is not None and stored != agent.is_active:
            AgentStateEntry.objects.create(
                agent=agent,
                agent_name=agent.name,
                is_active=agent.is_active,
                actor=actor,
            )


def stop_agent(agent: Agent, actor: AbstractBaseUser) -> None:
    """Stop the agent: write the flag only, refuse its open calls, record the stop.

    Only ``is_active`` is written, so a key that another person made after the
    agent was read stays: a full save would write the old key hash back. The
    refusal of the open calls and the record are in the transaction of the save
    (``save_agent()``). Stopping an agent that is already stopped changes
    nothing and writes no record.

    Args:
        agent: The agent of the call that the person decided to stop.
        actor: The person who stops it, named in the record.
    """
    agent.is_active = False
    save_agent(agent, actor, update_fields=["is_active"])
