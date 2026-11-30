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
from django.db.models.signals import m2m_changed, post_delete, pre_delete

from reststroke.arrivals import REQUESTER_LEFT_LIST
from reststroke.models import Agent, Call
from reststroke.statuses import CallStatus

OPEN = (CallStatus.PENDING, CallStatus.ACCEPTED)
LEFT = ("post_remove", "post_clear")


def refuse_calls_outside_the_list(
    agent_ids: Iterable[Any], requester_ids: Iterable[Any] | None = None
) -> None:
    """Refuse the open calls whose requester the list of their agent does not name.

    The search is limited to the agents ``agent_ids``, and to ``requester_ids``
    when they are given. Each of these agents is locked first, in pk order,
    whether or not it has an open call yet, in the transaction of the change of
    the list, and the open calls are read in a later statement. The arrival
    reads the agent under a shared lock and then reads the list again, so a call
    that arrives while the list changes either is stored before this lock is
    free, and is refused here, or waits for this lock and is refused by its own
    read (#267).
    """
    with transaction.atomic():
        agents = Agent.objects.select_for_update().filter(pk__in=list(agent_ids))
        for agent in agents.order_by("pk"):
            calls = Call.objects.filter(agent=agent, status__in=OPEN)
            if requester_ids is not None:
                calls = calls.filter(requester__in=list(requester_ids))
            requesters = {
                call.requester_id: call.requester
                for call in calls.select_related("requester")
            }
            outside = [
                pk
                for pk, requester in requesters.items()
                if not agent.may_act_for(requester)
            ]
            if outside:
                agent._refuse_open_calls(REQUESTER_LEFT_LIST, outside)


def _listing(group_ids: Iterable[Any]) -> list[Any]:
    """Return the pk of each agent whose list holds one of the groups."""
    return list(
        Agent.objects.filter(requester_groups__in=list(group_ids)).values_list(
            "pk", flat=True
        )
    )


def _list_changed(sender: Any, instance: Any, action: str, **kwargs: Any) -> None:
    """Refuse the open calls of the agent when its requesters or groups shrink."""
    if action in LEFT:
        refuse_calls_outside_the_list([instance.pk])


def _groups_of_person_changed(
    sender: Any, instance: Any, action: str, reverse: bool, pk_set: Any, **kwargs: Any
) -> None:
    """Refuse the open calls of a person who left a group of an agent list.

    ``user.groups.remove()`` gives the person and the groups; ``clear()`` gives
    no group, so ``pre_clear`` keeps them. ``group.user_set.remove()`` gives the
    group, so the agents that list it are searched.
    """
    if reverse:
        if action in LEFT:
            refuse_calls_outside_the_list(_listing([instance.pk]))
        return
    if action == "pre_clear":
        instance._reststroke_left_groups = list(
            instance.groups.values_list("pk", flat=True)
        )
    elif action in LEFT:
        left = pk_set
        if action == "post_clear":
            left = instance.__dict__.pop("_reststroke_left_groups", [])
        refuse_calls_outside_the_list(_listing(left), requester_ids=[instance.pk])


def _group_to_delete(sender: Any, instance: Group, **kwargs: Any) -> None:
    """Keep the agents that list the group, while the through rows still exist."""
    instance._reststroke_listing = _listing([instance.pk])


def _group_deleted(sender: Any, instance: Group, **kwargs: Any) -> None:
    """Refuse the open calls that the deleted group was the only reason to allow."""
    refuse_calls_outside_the_list(instance.__dict__.pop("_reststroke_listing", []))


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
pre_delete.connect(
    _group_to_delete, sender=Group, dispatch_uid="reststroke_group_to_delete"
)
post_delete.connect(_group_deleted, sender=Group, dispatch_uid="reststroke_group")
