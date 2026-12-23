"""What the purge of the audit (#559) and the emptying of the content (#83) share.

Both read a retention in whole days, turn it into a cut, pick the calls whose
last audit entry is before the cut, and work on them in batches that lock their
rows. This module holds that part, so that a change reaches both.
"""

from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta

from django.db import transaction
from django.db.models import Exists, OuterRef, Q, QuerySet

from reststroke.models import AuditEntry
from reststroke.utils.days import day_of, midnight_of

BATCH_SIZE = 500


class InvalidRetention(ValueError):
    """Raised when the retention is not a whole number of days that a date holds."""


def cut_for(retention_days: object, now: datetime) -> datetime:
    """Return the cut: midnight, ``retention_days`` days before the day of ``now``.

    Args:
        retention_days: A whole number of days, 0 included. A boolean, a text,
            a negative number or a number too large for a date is refused.
        now: The current time.

    Returns:
        The aware time before which a record is old.

    Raises:
        InvalidRetention: When the retention is not valid.
    """
    if isinstance(retention_days, bool) or not isinstance(retention_days, int):
        raise InvalidRetention("The retention must be a whole number of days.")
    if retention_days < 0:
        raise InvalidRetention("The retention cannot be negative.")
    try:
        cut = midnight_of(day_of(now) - timedelta(days=retention_days))
        cut.astimezone(UTC)
    except OverflowError as error:
        raise InvalidRetention("The retention is too large for a date.") from error
    return cut


def deadline_over(now: datetime) -> Q:
    """Match the calls with no deadline or a deadline at or before ``now``.

    The gate still reads a call until its deadline, so the purge and the
    emptying leave a call whose deadline is after ``now``.
    """
    return Q(deadline__isnull=True) | Q(deadline__lte=now)


def with_entries_all_before(calls: QuerySet, cut: datetime) -> QuerySet:
    """Keep the calls that have an audit entry and none at the cut or later.

    A call with no entry is left out, because the cut has no entry to compare
    with.
    """
    entries = AuditEntry.objects.filter(call=OuterRef("pk"))
    return calls.filter(Exists(entries), ~Exists(entries.filter(created_at__gte=cut)))


def in_locked_batches[Result](
    candidates: QuerySet, handle: Callable[[list[int]], Result]
) -> Iterator[Result]:
    """Run ``handle`` on the rows of ``candidates``, one transaction for each batch.

    A batch locks its rows and skips the rows that another transaction holds,
    then reads the candidates again under the lock, because a write that
    committed in between can have changed what makes a row a candidate: such a
    row stays out of the run. ``handle`` gets the primary keys of the batch and
    runs inside the transaction, so what it writes stays or goes together. The
    result of ``handle`` is yielded after the batch committed: a batch that
    fails yields nothing, and a run that stops leaves only whole batches.

    Args:
        candidates: The rows to work on. A row that ``handle`` leaves in the
            queryset is found again, so ``handle`` must remove it from the
            candidates (delete it or change what selects it).
        handle: The work on one batch.

    Yields:
        The result of ``handle`` for each batch that committed.
    """
    left_out: set[int] = set()
    while True:
        with transaction.atomic():
            locked = list(
                candidates.exclude(pk__in=left_out)
                .select_for_update(skip_locked=True)
                .order_by("pk")
                .values_list("pk", flat=True)[:BATCH_SIZE]
            )
            if not locked:
                return
            pks = list(candidates.filter(pk__in=locked).values_list("pk", flat=True))
            left_out.update(set(locked) - set(pks))
            result = handle(pks)
        yield result
