"""The record of each run of a scheduled command (#52).

Every scheduler runs the command and reststroke cannot read its records, so
each command of ``reststroke.scheduled_jobs.SCHEDULED_JOBS`` records its own
runs with ``recorded_run()``: one ``ScheduledJobRun`` row, committed before the
work and updated at its end.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from reststroke.models import ScheduledJobRun

MAX_ERROR_LENGTH = ScheduledJobRun._meta.get_field("error").max_length


class SettingError(CommandError):
    """A command error whose whole text reststroke writes, so that the history keeps it."""


@dataclass
class RunRecord:
    """What the run tells the history at its end.

    Attributes:
        count: The number of rows removed or emptied, or ``None`` when the run
            has no count (not 0, which says that it removed nothing).
    """

    count: int | None = None


def job_name(command: BaseCommand) -> str:
    """Return the name of the management command, which is the name of its module."""
    return type(command).__module__.rpartition(".")[2]


def error_text(error: BaseException) -> str:
    """Return what the history keeps of an error: at most 500 characters.

    A ``SettingError`` keeps its message. Any other error keeps only the class
    names of the error and of its cause, because a database error can quote the
    values of a row, and a command can quote such an error in its own.
    """
    if isinstance(error, SettingError):
        text = str(error)
    else:
        text = type(error).__name__
        if error.__cause__ is not None:
            text += f" caused by {type(error.__cause__).__name__}"
    return text[:MAX_ERROR_LENGTH]


@contextmanager
def recorded_run(command: BaseCommand) -> Iterator[RunRecord]:
    """Record one run of ``command``: its row first, its end after the work.

    The row (job, start) is written before the work, so a run that cannot write
    it does no work and raises, and a run that stops during its work keeps a
    row with no end. At the end the row gets the end, the result and the count
    that the body set. An exception, ``KeyboardInterrupt`` and ``SystemExit``
    included, gives "failed", then goes on. A run inside a transaction of its
    caller loses its row when that transaction rolls back.

    Args:
        command: The management command that runs.

    Yields:
        The record that the body fills with its count.
    """
    row = ScheduledJobRun.objects.create(
        job=job_name(command), started_at=timezone.now()
    )
    record = RunRecord()
    try:
        yield record
    except BaseException as error:
        _end(row, record, ScheduledJobRun.RunResult.FAILED, error_text(error))
        raise
    _end(row, record, ScheduledJobRun.RunResult.SUCCEEDED, "")


def _end(
    row: ScheduledJobRun,
    record: RunRecord,
    result: ScheduledJobRun.RunResult,
    error: str,
) -> None:
    row.ended_at = timezone.now()
    row.result = result
    row.count = record.count
    row.error = error
    row.save(update_fields=["ended_at", "result", "count", "error"])
