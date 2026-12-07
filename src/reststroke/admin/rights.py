from django.contrib import admin

from reststroke.models import (
    AgentToolRight,
    CallRight,
    DecisionRight,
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
