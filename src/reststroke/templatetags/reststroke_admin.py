"""Template tags of the admin pages of reststroke."""

from typing import Any

from django import template
from django.urls import reverse

from reststroke.late_jobs import late_jobs

register = template.Library()


@register.inclusion_tag("admin/reststroke/late_jobs.html", takes_context=True)
def late_job_warnings(context: template.Context) -> dict[str, Any]:
    """List the late scheduled jobs for a person who may view their history.

    A person without the view permission of the history gets no line.
    """
    user = context["request"].user
    if not user.has_perm("reststroke.view_scheduledjobrun"):
        return {"jobs": []}
    return {
        "jobs": late_jobs(),
        "history_url": reverse("admin:reststroke_scheduledjobrun_changelist"),
    }
