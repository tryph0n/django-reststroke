"""The open calls of a requester who leaves the list of an agent (#267).

The list of an agent is two many-to-many fields, and a person can leave a group
of the list. None of these changes calls ``Agent.save()``, so a signal on each
one refuses the open calls of the requesters that the list no longer names. The
refusal is for good, as for a disabled agent: the person may have left the list
because the key was in other hands.

A save that writes several entries runs in ``one_change()``, so that the
refusal reads the list once, at the end of the save: a form writes each field
with ``set()``, which removes before it adds, and writes the fields one after
the other. Outside it, each removal refuses at once.
"""

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import transaction
from django.db.models.signals import m2m_changed, post_delete, pre_delete

from reststroke.model_listeners import listen_to_models_of
from reststroke.models import Agent, Call
from reststroke.statuses import OPEN_STATUSES, REQUESTER_LEFT_LIST

LEFT = ("post_remove", "post_clear")

# Inside one_change(): the pk of each agent to check at its end, with the pks of
# the requesters to check, or None for each requester. Outside it: None.
_noted: ContextVar[dict[Any, set[Any] | None] | None] = ContextVar(
    "reststroke_one_change", default=None
)


@contextmanager
def one_change() -> Iterator[None]:
    """Refuse the open calls once, at the end of a change that writes several entries.

    A requester who moves from one entry of a list to another (from the person
    to a group that holds them, or from one listed group to another) is named by
    no entry between the removal and the addition, so a refusal at each removal
    would refuse their calls. Inside this block, a removal only notes the
    agents; at its end, in its transaction, one search checks them all, with the
    list after the whole change, in the way of ``_refuse()``. A block inside
    another one joins it: the search runs at the end of the outer block.
    """
    if _noted.get() is not None:
        with transaction.atomic():
            yield
        return
    noted: dict[Any, set[Any] | None] = {}
    with transaction.atomic():
        token = _noted.set(noted)
        try:
            yield
        finally:
            _noted.reset(token)
        _refuse(noted)


def refuse_calls_outside_the_list(
    agent_ids: Iterable[Any], requester_ids: Iterable[Any] | None = None
) -> None:
    """Refuse the open calls whose requester the list of their agent does not name.

    The search is limited to the agents ``agent_ids``, and to ``requester_ids``
    when they are given. Inside ``one_change()``, the agents are only noted, and
    the search runs at the end of the block.
    """
    requesters = None if requester_ids is None else set(requester_ids)
    agents = dict.fromkeys(agent_ids, requesters)
    noted = _noted.get()
    if noted is None:
        _refuse(agents)
        return
    for pk, ids in agents.items():
        if pk not in noted:
            noted[pk] = ids
        elif noted[pk] is not None:
            noted[pk] = None if ids is None else noted[pk] | ids


def _refuse(agents: dict[Any, set[Any] | None]) -> None:
    """Refuse the open calls of ``agents`` (pk to requester pks) outside their list.

    Each agent is locked first, in pk order, whether or not it has an open call
    yet, in the transaction of the change of the list, and the open calls are
    read in a later statement. The arrival reads the agent under a shared lock
    and then reads the list again, so a call that arrives while the list changes
    either is stored before this lock is free, and is refused here, or waits for
    this lock and is refused by its own read (#267).
    """
    with transaction.atomic():
        locked = Agent.objects.select_for_update().filter(pk__in=list(agents))
        for agent in locked.order_by("pk"):
            calls = Call.objects.filter(agent=agent, status__in=OPEN_STATUSES)
            requester_ids = agents[agent.pk]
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


def _connect_group(model: type) -> None:
    """Connect the delete receivers to the group model or to a proxy of it."""
    pre_delete.connect(
        _group_to_delete, sender=model, dispatch_uid="reststroke_group_to_delete"
    )
    post_delete.connect(_group_deleted, sender=model, dispatch_uid="reststroke_group")


listen_to_models_of(Group, _connect_group, "reststroke_group_proxy")
