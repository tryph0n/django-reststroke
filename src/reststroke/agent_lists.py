"""The open calls of a requester who leaves the list of an agent (#267).

The list of an agent is two many-to-many fields, and a person can leave a group
of the list. None of these changes calls ``Agent.save()``, so a signal on each
one refuses the open calls of the requesters that the list no longer names. The
refusal is for good, as for a disabled agent: the person may have left the list
because the key was in other hands.
"""

from collections.abc import Iterable
from typing import Any

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import transaction
from django.db.models.signals import m2m_changed, post_delete

from reststroke.arrivals import REQUESTER_LEFT_LIST
from reststroke.models import Agent, Call
from reststroke.statuses import CallStatus

OPEN = (CallStatus.PENDING, CallStatus.ACCEPTED)
LEFT = ("post_remove", "post_clear")


def refuse_calls_outside_the_list(
    agent_ids: Iterable[Any] | None = None, requester_ids: Iterable[Any] | None = None
) -> None:
    """Refuse the open calls whose requester the list of their agent does not name.

    The search is limited to ``agent_ids`` and to ``requester_ids`` when they are
    given. Each agent that has such a call is locked first, in order, in the
    transaction of the change of the list. The arrival of a call reads the agent
    under a shared lock and then reads the list again, so a call that arrives
    while the list changes either waits for this lock and is refused by its own
    read, or is stored first and is refused here (#267).
    """
    open_calls = Call.objects.filter(status__in=OPEN)
    if agent_ids is not None:
        open_calls = open_calls.filter(agent__in=agent_ids)
    if requester_ids is not None:
        open_calls = open_calls.filter(requester__in=requester_ids)
    with transaction.atomic():
        concerned = open_calls.values_list("agent", flat=True).distinct()
        agents = Agent.objects.select_for_update().filter(pk__in=concerned)
        for agent in agents.order_by("pk"):
            calls = open_calls.filter(agent=agent).select_related("requester")
            requesters = {call.requester_id: call.requester for call in calls}
            outside = [
                pk
                for pk, requester in requesters.items()
                if not agent.may_act_for(requester)
            ]
            if outside:
                agent._refuse_open_calls(REQUESTER_LEFT_LIST, outside)


def _list_changed(sender: Any, instance: Any, action: str, **kwargs: Any) -> None:
    """Refuse the open calls of the agent when its requesters or groups shrink."""
    if action in LEFT:
        refuse_calls_outside_the_list(agent_ids=[instance.pk])


def _groups_of_person_changed(
    sender: Any, instance: Any, action: str, reverse: bool, pk_set: Any, **kwargs: Any
) -> None:
    """Refuse the open calls of a person who left a group of an agent list.

    ``user.groups.remove()`` gives the person; ``group.user_set.remove()`` gives
    the group, so the agents that list the group are searched.
    """
    if action not in LEFT:
        return
    if not reverse:
        refuse_calls_outside_the_list(requester_ids=[instance.pk])
    else:
        refuse_calls_outside_the_list(
            agent_ids=Agent.objects.filter(requester_groups=instance).values("pk")
        )


def _group_deleted(sender: Any, **kwargs: Any) -> None:
    """Refuse the open calls that a deleted group was the only reason to allow."""
    refuse_calls_outside_the_list()


m2m_changed.connect(
    _list_changed, sender=Agent.requesters.through, dispatch_uid="reststroke_requesters"
)
m2m_changed.connect(
    _list_changed,
    sender=Agent.requester_groups.through,
    dispatch_uid="reststroke_requester_groups",
)
m2m_changed.connect(
    _groups_of_person_changed,
    sender=get_user_model().groups.through,
    dispatch_uid="reststroke_groups_of_person",
)
post_delete.connect(_group_deleted, sender=Group, dispatch_uid="reststroke_group")
