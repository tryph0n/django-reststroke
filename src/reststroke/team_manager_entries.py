"""Write the records of the removals of a manager of a team (#535).

``TeamManager.save()`` writes the records of a naming and of a change. A
removal has three paths: the delete page, the action "delete selected", and a
cascade (the naming goes with its group or its person). They all end in a
``post_delete`` signal of the naming, so one receiver writes the record of
each removal and no path writes a second one. A ``pre_delete`` receiver locks
the row first, so two deletes of one naming at the same time write one record.
The admin paths tell the receiver who acts with
``reststroke.right_entries.acting_as()``; code and a cascade have no person.
"""

from typing import Any

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db.models.signals import post_delete, pre_delete

from reststroke.models import TeamManager
from reststroke.right_entries import current_actor


def _naming_locked(sender: type, instance: TeamManager, **kwargs: Any) -> None:
    """Lock the row of a naming before its delete, and read its stored pair.

    The Collector sends ``post_delete`` even when the DELETE removed no row, so
    two deletes of one naming at the same time would both write a record. The
    second one waits here for the first one, finds no row and writes none. A
    change that commits between the load of the instance and the lock moves the
    pair, so the instance takes the stored pair, and the record names the pair
    that the delete removes.
    """
    rows = sender.objects.select_for_update(no_key=True).filter(pk=instance.pk)
    stored = rows.values_list("person_id", "group_id").first()
    instance.still_stored = stored is not None
    if stored is not None:
        instance.person_id, instance.group_id = stored


def _naming_removed(
    sender: type, instance: TeamManager, origin: Any, **kwargs: Any
) -> None:
    """Record the removal of a naming, with the person of ``acting_as()`` if any.

    The record keeps no link to a group or a person that the same delete removes:
    a delete that starts from a group empties the link to the team, and one that
    starts from a user empties the link to the manager. A proxy or a subclass of
    the group or the user model counts as the model, because its delete removes
    the same row.
    """
    if not instance.still_stored:
        return
    deleted = getattr(origin, "model", type(origin))
    instance.record(
        named=False,
        actor=current_actor(),
        keep_group=not issubclass(deleted, Group),
        keep_person=not issubclass(deleted, get_user_model()),
    )


pre_delete.connect(
    _naming_locked, sender=TeamManager, dispatch_uid="reststroke_naming_locked"
)
post_delete.connect(
    _naming_removed, sender=TeamManager, dispatch_uid="reststroke_naming_removed"
)
