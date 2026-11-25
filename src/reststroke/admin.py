from django.contrib import admin
from django.db import models
from django.db.models.fields.related import ForeignKey
from django.forms import ModelChoiceField
from django.http import HttpRequest

from reststroke.models import AgentSession, Call, DecisionRight, Rule, RuleRight
from reststroke.rights import can_write_rules, rule_tools


@admin.register(DecisionRight)
class DecisionRightAdmin(admin.ModelAdmin):
    """Sets which groups decide the calls to which tools.

    The standard model permissions control who sets the rights.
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


@admin.register(Rule)
class RuleAdmin(admin.ModelAdmin):
    """Sets the rules on the tools.

    The model permissions are not enough: a person also needs a right to write
    rules on the tool of the rule. No bulk action, so each delete checks its tool.
    """

    actions = None
    fields = ("tool", "effect", "argument", "value")
    list_display = ("tool", "effect", "argument", "value", "created_at")
    list_filter = ("effect", "tool")

    def has_add_permission(self, request: HttpRequest) -> bool:
        """Allow an addition to a person with a right on at least one tool."""
        return super().has_add_permission(request) and rule_tools(request.user).exists()

    def has_change_permission(
        self, request: HttpRequest, obj: Rule | None = None
    ) -> bool:
        """Allow a change to a person with the right on the tool of the rule."""
        return super().has_change_permission(request, obj) and (
            obj is None or can_write_rules(request.user, obj.tool)
        )

    def has_delete_permission(
        self, request: HttpRequest, obj: Rule | None = None
    ) -> bool:
        """Allow a deletion to a person with the right on the tool of the rule."""
        return super().has_delete_permission(request, obj) and (
            obj is None or can_write_rules(request.user, obj.tool)
        )

    def formfield_for_foreignkey(
        self, db_field: ForeignKey, request: HttpRequest, **kwargs: object
    ) -> ModelChoiceField | None:
        """Offer only the tools on which the person can write rules."""
        if db_field.name == "tool":
            kwargs["queryset"] = rule_tools(request.user)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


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
