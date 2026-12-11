"""Record the persons added to or removed from a group (#472).

One receiver of ``m2m_changed`` on the groups of a person writes the records,
from both sides (``user.groups`` and ``group.user_set``) and for ``add()``,
``remove()``, ``set()`` and ``clear()``. Only a real change writes a record.
Django reads the rows that ``add()`` adds without a lock, gives the rows that
were submitted for a removal, and none for ``clear()``, so the receiver locks
the persons (``FOR NO KEY UPDATE``) and reads the rows that exist before the
change, and writes the records after it, in its transaction: a failed record
cancels the change, and two requests that add the same pair write one record.
The group of a person that is deleted sends no signal and writes no record; the
records of the rights say that the group lost them (#470). The admin tells the
receiver who acts with ``reststroke.right_entries.acting_as()``.
"""

from typing import Any

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db.models.signals import m2m_changed

from reststroke.models import GroupMembershipEntry
from reststroke.right_entries import current_actor

_through = get_user_model().groups.through
_person_field = get_user_model().groups.field.m2m_field_name()
_group_field = get_user_model().groups.field.m2m_reverse_field_name()


def _write(pairs: list[tuple[Any, Any]], added: bool) -> None:
    """Write one record for each (person pk, group pk) pair."""
    if not pairs:
        return
    names = dict(
        Group.objects.filter(pk__in={group for _, group in pairs}).values_list(
            "pk", "name"
        )
    )
    actor = current_actor()
    GroupMembershipEntry.objects.bulk_create(
        GroupMembershipEntry(
            person_id=person,
            group_id=group,
            group_name=names[group],
            added=added,
            actor=actor,
        )
        for person, group in pairs
    )


def _lock_persons(instance: Any, reverse: bool, pk_set: Any) -> None:
    """Lock the rows of the persons whose groups change, in pk order.

    The lock is ``FOR NO KEY UPDATE``, as ``_lock_requester()`` of the arrival
    takes it: the deferred foreign key checks of a concurrent commit take
    ``FOR KEY SHARE`` on a person row that a call, a record or an agent list
    cites, and ``FOR UPDATE`` would deadlock with them. Taking it first keeps the
    order of #267 (the person, then the agent, then the calls) for a code that
    removes and then adds outside ``one_change()``.
    """
    if not reverse:
        persons: Any = [instance.pk]
    elif pk_set is not None:
        persons = pk_set
    else:
        persons = _through.objects.filter(**{_group_field: instance.pk}).values(
            f"{_person_field}_id"
        )
    users = get_user_model()._default_manager
    list(
        users.select_for_update(no_key=True)
        .filter(pk__in=persons)
        .order_by("pk")
        .values_list("pk", flat=True)
    )


def _existing(instance: Any, reverse: bool, pk_set: Any) -> list[tuple[Any, Any]]:
    """Lock the persons, then return the (person pk, group pk) rows that exist.

    ``pk_set`` limits the rows (None: all the rows of the instance). The rows
    are locked too, so that two removals of the same pair see it once.
    """
    _lock_persons(instance, reverse, pk_set)
    rows = _through.objects.select_for_update().order_by("pk")
    if reverse:
        rows = rows.filter(**{_group_field: instance.pk})
        if pk_set is not None:
            rows = rows.filter(**{f"{_person_field}__in": pk_set})
    else:
        rows = rows.filter(**{_person_field: instance.pk})
        if pk_set is not None:
            rows = rows.filter(**{f"{_group_field}__in": pk_set})
    return list(rows.values_list(f"{_person_field}_id", f"{_group_field}_id"))


def _new(instance: Any, reverse: bool, pk_set: Any) -> list[tuple[Any, Any]]:
    """Return the (person pk, group pk) pairs that an addition really adds.

    Django reads the missing rows of ``add()`` without a lock, and inserts them
    with ``ignore_conflicts``, so two requests that add the same pair both get it
    in ``pk_set`` and would write two records. ``_existing()`` locks the persons
    and reads the rows that exist under that lock, so the request that comes
    second finds the pair and writes none.
    """
    if reverse:
        pairs = [(person, instance.pk) for person in sorted(pk_set)]
    else:
        pairs = [(instance.pk, group) for group in sorted(pk_set)]
    existing = set(_existing(instance, reverse, pk_set))
    return [pair for pair in pairs if pair not in existing]


def _groups_of_person_changed(
    sender: Any, instance: Any, action: str, reverse: bool, pk_set: Any, **kwargs: Any
) -> None:
    """Write the records of the persons added to or removed from groups."""
    if action in ("pre_remove", "pre_clear"):
        instance._reststroke_left_members = _existing(instance, reverse, pk_set)
    elif action in ("post_remove", "post_clear"):
        left = instance.__dict__.pop("_reststroke_left_members", [])
        _write(left, added=False)
    elif action == "pre_add":
        instance._reststroke_joined_members = _new(instance, reverse, pk_set)
    elif action == "post_add":
        joined = instance.__dict__.pop("_reststroke_joined_members", [])
        _write(joined, added=True)


m2m_changed.connect(
    _groups_of_person_changed,
    sender=_through,
    dispatch_uid="reststroke_membership_entries",
)
