from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from reststroke.admin.base import _ReadOnlyAdmin
from reststroke.models import ScheduledJobRun


@admin.register(ScheduledJobRun)
class ScheduledJobRunAdmin(_ReadOnlyAdmin):
    """Shows the history of the runs of the scheduled jobs, newest first."""

    actions = None
    ordering = ("-started_at",)
    fields = ("job", "started_at", "shown_end", "result", "count", "error")
    readonly_fields = ("shown_end",)
    list_display = ("job", "started_at", "shown_end", "result", "count", "error")
    list_filter = ("job", "result")

    @admin.display(description=ScheduledJobRun._meta.get_field("ended_at").verbose_name)
    def shown_end(self, run: ScheduledJobRun) -> object:
        """Return the end of the run, or the reason why it has none."""
        if run.ended_at is None:
            return _("running, or stopped before its end")
        return run.ended_at
