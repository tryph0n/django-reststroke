"""The scheduled jobs that are late, read from the history of the runs (#52)."""

from dataclasses import dataclass
from datetime import datetime

from django.db.models import Max
from django.utils import timezone

from reststroke import scheduled_jobs
from reststroke.models import ScheduledJobRun


@dataclass(frozen=True)
class LateJob:
    """A needed job with no successful run in time.

    Attributes:
        command: The name of the command of the job.
        last_success: The start of its last successful run, or ``None`` when it
            has none yet.
    """

    command: str
    last_success: datetime | None


def late_jobs(now: datetime | None = None) -> list[LateJob]:
    """Return the needed jobs whose last successful run is too old.

    A job is late when the start of its last successful run is older than its
    frequency plus its margin, or when it has no successful run. Runs that
    failed or have no end do not count. Reads the list at each call, so an entry
    that a host adds is checked with no other change.

    Args:
        now: The moment to compare with; the current time by default.
    """
    now = now or timezone.now()
    needed = [job for job in scheduled_jobs.SCHEDULED_JOBS if job.needed]
    last = dict(
        ScheduledJobRun.objects.filter(
            job__in=[job.command for job in needed],
            result=ScheduledJobRun.RunResult.SUCCEEDED,
        )
        .values_list("job")
        .annotate(last=Max("started_at"))
    )
    return [
        LateJob(job.command, last.get(job.command))
        for job in needed
        if job.command not in last
        or now - last[job.command] > job.frequency + job.margin
    ]
