from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, ClassVar

from django.db import models, router

from reststroke.statuses import (
    Transitions,
    check_transition,
)


class _StatusModel(models.Model):
    """A model whose status changes only as its ``transitions`` allow.

    The check runs at each save that writes the status, against the status
    stored in the database. The bulk operations (``QuerySet.update``,
    ``bulk_create``, ``bulk_update``) skip it, as they skip ``save()``. The
    check does not lock the row: a caller that decides a status locks the row
    first (for example with ``select_for_update``) or uses a conditional update.
    """

    transitions: ClassVar[Transitions]

    class Meta:
        abstract = True

    def save(self, **kwargs: Any) -> None:
        """Save the row, or raise ``TransitionNotAllowed``."""
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            update_fields = kwargs["update_fields"] = frozenset(update_fields)
        if update_fields is None or "status" in update_fields:
            old = self._stored_status(kwargs.get("using"))
            check_transition(self.transitions, old, self.status)
        super().save(**kwargs)

    def _stored_status(self, using: str | None) -> str | None:
        # Not _state.adding: a new instance with the primary key of a row
        # updates that row.
        if self.pk is None:
            return None
        using = using or router.db_for_write(type(self), instance=self)
        rows = type(self)._base_manager.using(using).filter(pk=self.pk)
        return rows.values_list("status", flat=True).first()


class AppendOnlyError(Exception):
    """Raised when code tries to change or delete an audit row."""


_purging: ContextVar[bool] = ContextVar("reststroke_purging", default=False)


@contextmanager
def _allow_purge() -> Iterator[None]:
    """Let the querysets of the audit models delete, in this context only.

    Only the audit purge uses it. A context variable belongs to the thread (or
    the task) that sets it, so a delete from another thread of the process is
    still refused during a run. The deletion of one instance stays refused.
    """
    token = _purging.set(True)
    try:
        yield
    finally:
        _purging.reset(token)


class _AppendOnlyQuerySet(models.QuerySet):
    """A queryset that adds rows and refuses every change.

    It also refuses every deletion outside the audit purge (``_allow_purge()``).
    """

    def update(self, **kwargs: Any) -> int:
        """Refuse the change."""
        raise AppendOnlyError(f"{self.model.__name__} rows cannot be changed.")

    def delete(self) -> tuple[int, dict[str, int]]:
        """Refuse the deletion, except inside ``_allow_purge()``."""
        if not _purging.get():
            raise AppendOnlyError(f"{self.model.__name__} rows cannot be deleted.")
        return super().delete()

    def bulk_update(self, *args: Any, **kwargs: Any) -> int:
        """Refuse the change."""
        raise AppendOnlyError(f"{self.model.__name__} rows cannot be changed.")

    def bulk_create(self, *args: Any, **kwargs: Any) -> list[Any]:
        """Add the rows, but refuse an insert that updates a row on conflict."""
        if kwargs.get("update_conflicts"):
            raise AppendOnlyError(f"{self.model.__name__} rows cannot be changed.")
        return super().bulk_create(*args, **kwargs)


class _AppendOnlyModel(models.Model):
    """A row of the audit: added once, never changed, deleted only by the purge.

    ``save()`` only inserts and ``delete()`` is refused. The command
    ``purge_audit`` is the one way to remove rows, once they are older than the
    retention in the setting ``RESTSTROKE_AUDIT_RETENTION_DAYS`` (``reststroke.audit_purge``): outside a run,
    each deletion is refused. The manager refuses ``update``, ``delete``, ``bulk_update`` and ``bulk_create`` with
    ``update_conflicts``. The admin "delete" action calls none of these, so the
    admins of these models give no change or delete permission. Raw SQL is not
    covered. The ``SET_NULL`` of a deleted tool bypasses the manager: it stays
    allowed.
    """

    objects = _AppendOnlyQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, **kwargs: Any) -> None:
        """Insert the row, or raise ``AppendOnlyError`` for a row that exists."""
        if not self._state.adding:
            raise AppendOnlyError(f"{type(self).__name__} rows cannot be changed.")
        # A new instance with the pk of a row would otherwise update that row.
        kwargs["force_insert"] = True
        super().save(**kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        """Refuse the deletion."""
        raise AppendOnlyError(f"{type(self).__name__} rows cannot be deleted.")
