"""The commands that a host runs on a schedule (#52).

reststroke installs no job and recommends no scheduler: the host chooses it.
This module lists the commands that need one, with the frequency that the docs
advise, so that a scheduler app can create the jobs from the list and the late
warning of the admin can read the history of the runs
(``reststroke.scheduled_runs``). A new scheduled command records its runs with
``recorded_run()``, adds one entry to ``SCHEDULED_JOBS`` and one row to the table
of ``doc/how-to/scheduled-jobs.md``, and changes no code of the history or the
warning.
"""

from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings

AUDIT_RETENTION_SETTING = "RESTSTROKE_AUDIT_RETENTION_DAYS"
CONTENT_RETENTION_SETTING = "RESTSTROKE_CONTENT_RETENTION_DAYS"


@dataclass(frozen=True)
class ScheduledJob:
    """One command that a host runs on a schedule.

    Attributes:
        command: The name of the management command.
        frequency: How often the docs advise to run it.
        setting: The name of the setting that the host must set for the job to
            be needed, or ``None`` when the job is always needed. A setting is
            set when the settings have it, whatever its value, as the commands
            read it, so that a wrong value fails the run and the warning shows.
        margin: How long after ``frequency`` a job still counts as on time.
            Internal: it is not part of the public API.
    """

    command: str
    frequency: timedelta
    setting: str | None
    margin: timedelta

    @property
    def needed(self) -> bool:
        """Whether the job is needed now: always, or when its setting is set."""
        return self.setting is None or hasattr(settings, self.setting)


SCHEDULED_JOBS: tuple[ScheduledJob, ...] = (
    ScheduledJob(
        command="expire_calls",
        frequency=timedelta(minutes=1),
        setting=None,
        margin=timedelta(minutes=10),
    ),
    ScheduledJob(
        command="purge_audit",
        frequency=timedelta(days=1),
        setting=AUDIT_RETENTION_SETTING,
        margin=timedelta(days=1),
    ),
    ScheduledJob(
        command="empty_content",
        frequency=timedelta(days=1),
        setting=CONTENT_RETENTION_SETTING,
        margin=timedelta(days=1),
    ),
)
