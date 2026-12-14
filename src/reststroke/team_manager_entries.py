"""Write the records of the removals of a manager of a team (#535).

``TeamManager.save()`` writes the records of a naming and of a change. A
removal has three paths: the delete page, the action "delete selected", and a
cascade (the naming goes with its group or its person). They all end in a
``post_delete`` signal of the naming, so one receiver writes the record of
each removal and no path writes a second one. A ``pre_delete`` receiver locks
the row first, so two deletes of one naming at the same time write one record.
The admin paths tell the receiver who acts with
``reststroke.right_entries.acting_as()``; code and a cascade have no person.
Django sends the delete signals with the model of the deleted objects as the
sender, so the receivers listen to ``TeamManager`` and to each proxy of it,
also one that a host defines after this module loads.
"""

from typing import Any

from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db.models.signals import class_prepared, post_delete, pre_delete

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
    rows = TeamManager._base_manager.select_for_update(no_key=True).filter(
        pk=instance.pk
    )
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


def _listen_to(sender: type, **kwargs: Any) -> None:
    """Connect the receivers of the deletes to a model on the table of the namings.

    A receiver with no sender would also run for every other model, and its
    listener would stop the fast delete of each of them.
    """
    if sender._meta.concrete_model is not TeamManager:
        return
    pre_delete.connect(
        _naming_locked, sender=sender, dispatch_uid="reststroke_naming_locked"
    )
    post_delete.connect(
        _naming_removed, sender=sender, dispatch_uid="reststroke_naming_removed"
    )


for model in apps.get_models():
    _listen_to(model)
class_prepared.connect(_listen_to, dispatch_uid="reststroke_naming_proxy")
