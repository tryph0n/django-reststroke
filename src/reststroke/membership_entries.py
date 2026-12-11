"""Record the persons added to or removed from a group (#472).

One receiver of ``m2m_changed`` on the groups of a person writes the records,
from both sides (``user.groups`` and ``group.user_set``) and for ``add()``,
``remove()``, ``set()`` and ``clear()``. Only a real change writes a record.
Django gives the receiver the rows that ``add()`` really adds, but for a removal
it gives the rows that were submitted, and for ``clear()`` none, so the rows
that exist are read (and locked) before the removal, and the records are
written after it, in its transaction: a failed record cancels the change. The
group of a person that is deleted sends no signal and writes no record; the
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


def _existing(instance: Any, reverse: bool, pk_set: Any) -> list[tuple[Any, Any]]:
    """Lock and return the (person pk, group pk) rows that a removal will delete."""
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


def _groups_of_person_changed(
    sender: Any, instance: Any, action: str, reverse: bool, pk_set: Any, **kwargs: Any
) -> None:
    """Write the records of the persons added to or removed from groups."""
    if action in ("pre_remove", "pre_clear"):
        instance._reststroke_left_members = _existing(instance, reverse, pk_set)
    elif action in ("post_remove", "post_clear"):
        left = instance.__dict__.pop("_reststroke_left_members", [])
        _write(left, added=False)
    elif action == "post_add":
        if reverse:
            pairs = [(person, instance.pk) for person in pk_set]
        else:
            pairs = [(instance.pk, group) for group in pk_set]
        _write(pairs, added=True)


m2m_changed.connect(
    _groups_of_person_changed,
    sender=_through,
    dispatch_uid="reststroke_membership_entries",
)
