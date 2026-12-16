"""Record the changes of the superuser and active flags of a person (#473).

A receiver of ``pre_save`` on the user model keeps the stored flags on the
instance, and a receiver of ``post_save`` writes one record for each flag that
changed, in the transaction of the save: a failed record cancels the change
that the page of the users makes. The creation of a superuser writes one
"superuser set"; the creation of any other person writes none. A save with
``update_fields`` that names neither flag, as each sign-in does for
``last_login``, reads nothing and writes nothing. The two receivers lock
nothing: the user model belongs to the host, and two saves of the same person
at the same moment may both write a record. The person who acts comes from
``reststroke.right_entries.acting_as()``; the admin sets it for the save of the
flags (``save_model()``) and for the groups (``save_related()``).
"""

from typing import Any

from django.contrib.auth import get_user_model
from django.db.models.signals import post_save, pre_save

from reststroke.model_listeners import listen_to_models_of
from reststroke.models import PersonStatusEntry
from reststroke.right_entries import current_actor

_FIELDS = {
    "is_superuser": PersonStatusEntry.Flag.SUPERUSER,
    "is_active": PersonStatusEntry.Flag.ACTIVE,
}


def _watches(update_fields: Any) -> bool:
    """Say whether a save writes one of the two flags."""
    return update_fields is None or bool(_FIELDS.keys() & set(update_fields))


def _read_stored_flags(
    sender: Any,
    instance: Any,
    raw: bool,
    using: str,
    update_fields: Any,
    **kwargs: Any,
) -> None:
    """Keep the stored flags on the instance until ``post_save``."""
    instance.__dict__.pop("_reststroke_stored_flags", None)
    if raw or instance.pk is None or not _watches(update_fields):
        return
    instance._reststroke_stored_flags = (
        sender._base_manager.using(using)
        .filter(pk=instance.pk)
        .values(*_FIELDS)
        .first()
    )


def _changed(instance: Any, created: bool, update_fields: Any) -> list[str]:
    """Return the fields of the flags that this save changed."""
    if created:
        return ["is_superuser"] if instance.is_superuser else []
    stored = instance.__dict__.pop("_reststroke_stored_flags", None)
    if stored is None:
        return []
    saved = _FIELDS.keys() if update_fields is None else _FIELDS.keys() & update_fields
    return [
        field
        for field in _FIELDS
        if field in saved and stored[field] != getattr(instance, field)
    ]


def _write_changed_flags(
    sender: Any,
    instance: Any,
    created: bool,
    raw: bool,
    update_fields: Any,
    **kwargs: Any,
) -> None:
    """Write one record for each flag that the save changed."""
    if raw:
        return
    actor = current_actor()
    entries = [
        PersonStatusEntry(
            person=instance,
            flag=_FIELDS[field],
            is_set=getattr(instance, field),
            actor=actor,
        )
        for field in _changed(instance, created, update_fields)
    ]
    # On Django 5.2, bulk_create() opens a transaction even for an empty list.
    if entries:
        PersonStatusEntry.objects.bulk_create(entries)


def _connect_person(model: type) -> None:
    """Connect the save receivers to the user model or to a proxy of it."""
    pre_save.connect(
        _read_stored_flags, sender=model, dispatch_uid="reststroke_person_status_read"
    )
    post_save.connect(
        _write_changed_flags,
        sender=model,
        dispatch_uid="reststroke_person_status_write",
    )


listen_to_models_of(get_user_model(), _connect_person, "reststroke_person_status_proxy")
