from typing import Any

from django.contrib import admin
from django.db import models, transaction
from django.forms import ModelForm
from django.http import HttpRequest

from reststroke.admin.base import _ReadOnlyAdmin
from reststroke.models import (
    AgentToolRight,
    CallRight,
    DecisionRight,
    DecisionRightEntry,
    OwnCallRight,
    RuleRight,
)


class _RecordedRightAdmin(admin.ModelAdmin):
    """Write a record for each grant and removal of a right to decide (#470).

    The page of a right saves and deletes through ``save_model()`` and
    ``delete_model()``, and the action "delete selected" through
    ``delete_queryset()``, which does not call ``delete()`` of each right. Each
    path writes its records in the transaction of the change, so an error
    leaves the right as it was, and each right gets one record. A right that
    goes with its group or its tool is not on these paths.
    """

    entry_kind: DecisionRightEntry.Kind

    def _record(self, request: HttpRequest, right: Any, granted: bool) -> None:
        DecisionRightEntry.objects.create(
            kind=self.entry_kind,
            granted=granted,
            tool=right.tool,
            server_name=right.tool.server,
            tool_name=right.tool.name,
            group=right.group,
            group_name=right.group.name,
            actor=request.user,
        )

    def save_model(
        self, request: HttpRequest, obj: Any, form: ModelForm, change: bool
    ) -> None:
        """Save the right, and record the grant, or the move to a new pair."""
        with transaction.atomic():
            old = None
            if change and {"tool", "group"} & set(form.changed_data):
                old = type(obj).objects.select_related("tool", "group").get(pk=obj.pk)
            super().save_model(request, obj, form, change)
            if old is not None:
                self._record(request, old, granted=False)
            if old is not None or not change:
                self._record(request, obj, granted=True)

    def delete_model(self, request: HttpRequest, obj: Any) -> None:
        """Record the removal, then delete the right."""
        with transaction.atomic():
            self._record(request, obj, granted=False)
            super().delete_model(request, obj)

    def delete_queryset(self, request: HttpRequest, queryset: models.QuerySet) -> None:
        """Record the removal of each right, then delete them."""
        with transaction.atomic():
            for right in queryset.select_related("tool", "group"):
                self._record(request, right, granted=False)
            super().delete_queryset(request, queryset)


@admin.register(DecisionRight)
class DecisionRightAdmin(_RecordedRightAdmin):
    """Sets which groups decide the calls to which tools.

    The standard model permissions control who sets the rights.
    """

    entry_kind = DecisionRightEntry.Kind.DECIDE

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
class OwnCallRightAdmin(_RecordedRightAdmin):
    """Sets which groups decide their own calls, and so reserves them on a tool.

    A tool with at least one row reserves the decision of one's own call to
    these groups. The standard model permissions control who sets the rights.
    """

    entry_kind = DecisionRightEntry.Kind.DECIDE_OWN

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
