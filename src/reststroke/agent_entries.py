"""Save an agent and record its stop or restart (#471).

The change form of an agent in the admin, and later the stop from the inbox
(#468), save through ``save_agent()``, so the two write the same record.
"""

from django.contrib.auth.models import AbstractBaseUser
from django.db import transaction

from reststroke.models import Agent, AgentStateEntry


def save_agent(agent: Agent, actor: AbstractBaseUser) -> None:
    """Save the agent, and record a stop or a restart when the flag changes.

    The stored flag is read under a lock on the row, in the transaction of the
    save: two persons who stop the same agent at the same time read it one
    after the other, so only the first one changes it and writes a record. The
    form cannot tell, because it compares with a read of the row that takes no
    lock, so two saves at the same time would both see a change.
    The record and the refusal of the open calls (``Agent.save()``) are in the
    same transaction, so a failed record cancels the stop. A new agent has no
    stored row and writes no record.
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
        agent.save()
        if stored is not None and stored != agent.is_active:
            AgentStateEntry.objects.create(
                agent=agent,
                agent_name=agent.name,
                is_active=agent.is_active,
                actor=actor,
            )
