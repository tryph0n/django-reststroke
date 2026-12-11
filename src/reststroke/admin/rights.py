from django.contrib import admin

from reststroke.admin.base import _ReadOnlyAdmin
from reststroke.models import (
    AgentToolRight,
    CallRight,
    DecisionRight,
    DecisionRightEntry,
    OwnCallRight,
    RuleRight,
)


@admin.register(DecisionRight)
class DecisionRightAdmin(admin.ModelAdmin):
    """Sets which groups decide the calls to which tools.

    The standard model permissions control who sets the rights.
    """

    fields = ("tool", "group")
    list_display = ("tool", "group", "created_at")
    list_filter = ("group", "tool")


@admin.register(CallRight)
class CallRightAdmin(admin.ModelAdmin):
    """Sets which groups make calls to which tools.

    The standard model permissions control who sets the rights.
    """

    fields = ("tool", "group")
    list_display = ("tool", "group", "created_at")
    list_filter = ("group", "tool")


@admin.register(AgentToolRight)
class AgentToolRightAdmin(admin.ModelAdmin):
    """Sets which agents have the right to call which tools.

    The standard model permissions control who sets the rights.
    """

    fields = ("agent", "tool")
    list_display = ("agent", "tool", "created_at")
    list_filter = ("agent", "tool")


@admin.register(OwnCallRight)
class OwnCallRightAdmin(admin.ModelAdmin):
    """Sets which groups decide their own calls, and so reserves them on a tool.

    A tool with at least one row reserves the decision of one's own call to
    these groups. The standard model permissions control who sets the rights.
    """

    fields = ("tool", "group")
    list_display = ("tool", "group", "created_at")
    list_filter = ("group", "tool")


@admin.register(RuleRight)
class RuleRightAdmin(admin.ModelAdmin):
    """Sets which groups write the rules on which tools.

    The standard model permissions control who sets the rights.
    """

    fields = ("tool", "group")
    list_display = ("tool", "group", "created_at")
    list_filter = ("group", "tool")


@admin.register(DecisionRightEntry)
class DecisionRightEntryAdmin(_ReadOnlyAdmin):
    """Shows who granted or removed a right to decide, with filters."""

    actions = None
    list_display = (
        "__str__",
        "created_at",
        "kind",
        "granted",
        "server_name",
        "tool_name",
        "group_name",
        "actor",
    )
    list_filter = ("kind", "granted", "created_at")
    list_select_related = ("actor",)
