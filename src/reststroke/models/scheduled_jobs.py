from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class ScheduledJobRun(models.Model):
    """One run of a command of ``reststroke.scheduled_jobs.SCHEDULED_JOBS`` (#52).

    The row is committed when the run starts and updated when it ends, so it is
    not append-only: a run that stops with no Python exception (a kill, a crash)
    keeps its row with no end. ``job`` is the command name as text, so that the
    rows of a command that a later release removes stay readable. ``result`` is
    empty until the run ends, and a row with no end is never a success.
    ``count`` is the number of rows removed or emptied, or ``None`` when the run
    has none (``expire_calls``, or a run that failed before any count). ``error``
    is the text that ``reststroke.scheduled_runs`` keeps for a failed run.
    """

    class RunResult(models.TextChoices):
        SUCCEEDED = "succeeded", _("succeeded")
        FAILED = "failed", _("failed")

    job = models.CharField(_("job"), max_length=100)
    started_at = models.DateTimeField(_("start"))
    ended_at = models.DateTimeField(_("end"), null=True, blank=True)
    result = models.CharField(
        _("result"), max_length=20, choices=RunResult, blank=True, default=""
    )
    count = models.PositiveIntegerField(_("removed or emptied"), null=True, blank=True)
    error = models.CharField(_("error"), max_length=500, blank=True)

    class Meta:
        verbose_name = _("scheduled job run")
        verbose_name_plural = _("scheduled job runs")
        indexes = (
            models.Index(
                fields=["job", "-started_at"],
                condition=Q(result="succeeded"),
                name="reststroke_last_success",
            ),
            models.Index(fields=["-started_at", "-id"], name="reststroke_run_newest"),
        )

    def __str__(self) -> str:
        return f"{self.job} {timezone.localtime(self.started_at):%Y-%m-%d %H:%M:%S}"
