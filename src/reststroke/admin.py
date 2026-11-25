from django.contrib import admin
from django.db import models
from django.http import HttpRequest

from reststroke.models import AgentSession, Call, DecisionRight


@admin.register(DecisionRight)
class DecisionRightAdmin(admin.ModelAdmin):
    """Sets which groups decide the calls to which tools.

    The standard model permissions control who sets the rights.
    """

    fields = ("tool", "group")
    list_display = ("tool", "group", "created_at")
    list_filter = ("group", "tool")


class _ReadOnlyAdmin(admin.ModelAdmin):
    """Shows rows that only the services of reststroke write.

    A change, an addition or a deletion by hand would skip the decision
    services (rights, audit), so nobody gets them, superusers included. The
    view permission still lets a person read the rows.
    """

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(
        self, request: HttpRequest, obj: models.Model | None = None
    ) -> bool:
        return False

    def has_delete_permission(
        self, request: HttpRequest, obj: models.Model | None = None
    ) -> bool:
        return False


@admin.register(AgentSession)
class AgentSessionAdmin(_ReadOnlyAdmin):
    """Shows the sessions that the gates name."""

    list_display = ("__str__", "agent", "reference", "created_at")
    list_filter = ("agent",)
    search_fields = ("reference",)


@admin.register(Call)
class CallAdmin(_ReadOnlyAdmin):
    """Shows the calls.

    Only the decision buttons change a call. The names of the tool are copied
    on the call, so a call whose tool is removed stays readable.
    """

    list_display = (
        "__str__",
        "agent",
        "requester",
        "status",
        "created_at",
    )
    list_filter = ("status", "agent")
    search_fields = ("tool_name", "server_name")
