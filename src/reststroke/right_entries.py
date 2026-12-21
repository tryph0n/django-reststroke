"""Write the records of the removals of a right to decide (#470).

The admin of a right writes the records of an addition and of a change itself
(``reststroke.admin.rights``). A removal has three paths: the delete page of a
right, the action "delete selected", and a cascade (the right goes with its
group or its tool). They all end in a ``post_delete`` signal of the right, so
one receiver writes the record of each removal, and no path writes a second
one. A ``pre_delete`` receiver locks the row first, so two deletes of one right
at the same time write one record. The admin paths tell the receiver who acts
with ``acting_as()``; a cascade has no person, because reststroke does not know
who deleted the group or the tool.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from django.contrib.auth.models import AbstractBaseUser
from django.db.models.signals import post_delete, pre_delete

from reststroke.model_listeners import listen_to_models_of
from reststroke.models import DecisionRight, DecisionRightEntry, OwnCallRight

_KINDS = {
    DecisionRight: DecisionRightEntry.Kind.DECIDE,
    OwnCallRight: DecisionRightEntry.Kind.DECIDE_OWN,
}

# The fields that a record copies. A change of one of them removes the old right
# and grants the new one. Only a right to decide has a level.
_RECORDED_FIELDS = {
    DecisionRight: ("tool_id", "group_id", "level"),
    OwnCallRight: ("tool_id", "group_id"),
}

_actor: ContextVar[AbstractBaseUser | None] = ContextVar(
    "reststroke_right_actor", default=None
)


@contextmanager
def acting_as(user: AbstractBaseUser) -> Iterator[None]:
    """Name the person who acts, for the records of the removals inside the block."""
    token = _actor.set(user)
    try:
        yield
    finally:
        _actor.reset(token)


def current_actor() -> AbstractBaseUser | None:
    """Return the person of the enclosing ``acting_as()`` block, or None."""
    return _actor.get()


def recorded_values(right: DecisionRight | OwnCallRight) -> dict[str, Any]:
    """Return the values of the right that its record copies, by field name."""
    names = _RECORDED_FIELDS[type(right)._meta.concrete_model]
    return {name: getattr(right, name) for name in names}


def record_right(
    right: DecisionRight | OwnCallRight,
    granted: bool,
    actor: AbstractBaseUser | None,
    keep_links: bool = True,
) -> None:
    """Write the record that a right was granted or removed.

    The record copies the names of the tool and the group. ``keep_links`` is
    false when the tool or the group goes in the same delete: a link to a row
    that the delete removes would break the foreign key at the commit.
    """
    DecisionRightEntry.objects.create(
        kind=_KINDS[type(right)._meta.concrete_model],
        granted=granted,
        tool=right.tool if keep_links else None,
        server_name=right.tool.server,
        tool_name=right.tool.name,
        group=right.group if keep_links else None,
        group_name=right.group.name,
        level=recorded_values(right).get("level"),
        actor=actor,
    )


def _right_locked(
    sender: type, instance: DecisionRight | OwnCallRight, **kwargs: Any
) -> None:
    """Lock the row of a right before its delete, and read its stored values.

    The Collector sends ``post_delete`` even when the DELETE removed no row, so
    two deletes of one right at the same time would both write a record. The
    second one waits here for the first one, finds no row and writes none. A
    move that commits between the load of the instance and the lock changes the
    pair or the level, so the instance takes the stored values, and the record
    names what the delete removes.
    """
    names = _RECORDED_FIELDS[sender._meta.concrete_model]
    rows = sender._base_manager.select_for_update().filter(pk=instance.pk)
    stored = rows.values(*names).first()
    instance.still_stored = stored is not None
    if stored is not None:
        for name, value in stored.items():
            setattr(instance, name, value)


def _right_removed(
    sender: type, instance: DecisionRight | OwnCallRight, origin: Any, **kwargs: Any
) -> None:
    """Record the removal of a right, with the person of ``acting_as()`` if any."""
    if not instance.still_stored:
        return
    direct = isinstance(origin, sender) or getattr(origin, "model", None) is sender
    record_right(instance, granted=False, actor=current_actor(), keep_links=direct)


def _connect_right(model: type) -> None:
    """Connect the delete receivers to a right model or to a proxy of it."""
    name = model._meta.concrete_model.__name__
    pre_delete.connect(
        _right_locked, sender=model, dispatch_uid=f"reststroke_right_locked_{name}"
    )
    post_delete.connect(
        _right_removed, sender=model, dispatch_uid=f"reststroke_right_removed_{name}"
    )


for _model in _KINDS:
    listen_to_models_of(
        _model, _connect_right, f"reststroke_right_proxy_{_model.__name__}"
    )
