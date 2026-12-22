from typing import Any

from django.contrib import admin
from django.db import models, transaction
from django.forms import ModelForm
from django.http import HttpRequest
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from reststroke.admin.base import LockedChangeAdmin, _ReadOnlyAdmin
from reststroke.models import (
    AgentToolRight,
    CallRight,
    DecisionRight,
    DecisionRightEntry,
    GroupMembershipEntry,
    OwnCallRight,
    PersonStatusEntry,
    RuleRight,
    TeamManager,
    TeamManagerEntry,
)
from reststroke.right_entries import acting_as, record_right, recorded_values
from reststroke.rules.in_force import levels_given, rules_in_force
from reststroke.utils.days import day_of


class _RecordedRightAdmin(LockedChangeAdmin):
    """Write a record for each grant and removal of a right to decide (#470).

    The page of a right saves through ``save_model()``, which writes the records
    of an addition and of a change. A removal, on the delete page, in the action
    "delete selected" (its ``delete_queryset()`` does not call ``delete()`` of
    each right) or as a cascade, is recorded by the ``post_delete`` receiver of
    ``reststroke.right_entries``, so no path writes a second record. These paths
    only name the person with ``acting_as()``. Each record is written in the
    transaction of the change, so an error leaves the right as it was.
    """

    shown_fields = (
        "tool",
        "group",
    )

    def save_model(
        self, request: HttpRequest, obj: Any, form: ModelForm, change: bool
    ) -> None:
        """Save the right, and record the grant, or the move to a new right.

        The stored right is read under a lock on the row, on every change, and
        records are written when it differs from the saved one: two requests on
        the same right at the same time read it one after the other, so the
        second one removes what the first one granted. The read has no join:
        after a wait, PostgreSQL would check a join again with the row that the
        first request changed, and would drop the row.
        """
        with transaction.atomic():
            old = None
            if change:
                stored = type(obj).objects.select_for_update(no_key=True).get(pk=obj.pk)
                if recorded_values(stored) != recorded_values(obj):
                    old = stored
            super().save_model(request, obj, form, change)
            if old is not None:
                record_right(old, granted=False, actor=request.user)
            if old is not None or not change:
                record_right(obj, granted=True, actor=request.user)

    def delete_model(self, request: HttpRequest, obj: Any) -> None:
        """Delete the right; the receiver records the removal with the person."""
        with transaction.atomic(), acting_as(request.user):
            super().delete_model(request, obj)

    def delete_queryset(self, request: HttpRequest, queryset: models.QuerySet) -> None:
        """Delete the rights; the receiver records each removal with the person."""
        with transaction.atomic(), acting_as(request.user):
            super().delete_queryset(request, queryset)


@admin.register(DecisionRight)
class DecisionRightAdmin(_RecordedRightAdmin):
    """Sets which groups decide the calls to which tools, and up to which level.

    The standard model permissions control who sets the rights.
    """

    fields = ("tool", "group", "level")
    readonly_fields = ("levels_in_force",)
    list_display = ("tool", "group", "level", "created_at")
    list_filter = ("group", "tool")

    def get_fields(self, request: HttpRequest, obj: Any = None) -> list[str]:
        """Add the levels of the rules in force on the page of an existing right."""
        fields = list(super().get_fields(request, obj))
        return [*fields, "levels_in_force"] if obj is not None else fields

    @admin.display(description=_("Levels of the rules in force"))
    def levels_in_force(self, right: DecisionRight) -> str:
        """Say which levels the rules in force on the tool of the right give (#673).

        So that the person who raises a right sees which calls it opens. A
        notice only: the check of a decision reads the rules of the moment. A rule
        that has ended or not yet started is not counted, as for a call.
        """
        levels = levels_given(
            rules_in_force([right.tool_id])[right.tool_id], day_of(timezone.now())
        )
        if not levels:
            return str(_("No rule in force on this tool gives a level."))
        return ", ".join(str(level) for level in levels)


@admin.register(CallRight)
class CallRightAdmin(LockedChangeAdmin):
    """Sets which groups make calls to which tools.

    The standard model permissions control who sets the rights.
    """

    shown_fields = (
        "tool",
        "group",
    )

    fields = ("tool", "group")
    list_display = ("tool", "group", "created_at")
    list_filter = ("group", "tool")


@admin.register(AgentToolRight)
class AgentToolRightAdmin(LockedChangeAdmin):
    """Sets which agents have the right to call which tools.

    The standard model permissions control who sets the rights.
    """

    shown_fields = (
        "agent",
        "tool",
    )

    fields = ("agent", "tool")
    list_display = ("agent", "tool", "created_at")
    list_filter = ("agent", "tool")


@admin.register(OwnCallRight)
class OwnCallRightAdmin(_RecordedRightAdmin):
    """Sets which groups decide their own calls, and so reserves them on a tool.

    A tool with at least one row reserves the decision of one's own call to
    these groups. The standard model permissions control who sets the rights.
    """

    fields = ("tool", "group")
    list_display = ("tool", "group", "created_at")
    list_filter = ("group", "tool")


@admin.register(RuleRight)
class RuleRightAdmin(LockedChangeAdmin):
    """Sets which groups write the rules on which tools.

    The standard model permissions control who sets the rights.
    """

    shown_fields = (
        "tool",
        "group",
    )

    fields = ("tool", "group")
    list_display = ("tool", "group", "created_at")
    list_filter = ("group", "tool")


@admin.register(TeamManager)
class TeamManagerAdmin(LockedChangeAdmin):
    """Names the managers of a team, who see the decision counts of its members.

    The standard model permissions control who names the managers. A manager
    gets no right to decide, to write rules or to make calls.
    """

    shown_fields = (
        "person",
        "group",
    )

    fields = ("group", "person")
    list_display = ("group", "person", "created_at")
    list_filter = ("group",)

    def save_model(
        self, request: HttpRequest, obj: Any, form: ModelForm, change: bool
    ) -> None:
        """Save the naming; ``TeamManager.save()`` writes the records."""
        with acting_as(request.user):
            super().save_model(request, obj, form, change)

    def delete_model(self, request: HttpRequest, obj: Any) -> None:
        """Delete the naming; the receiver records the removal with the person."""
        with transaction.atomic(), acting_as(request.user):
            super().delete_model(request, obj)

    def delete_queryset(self, request: HttpRequest, queryset: models.QuerySet) -> None:
        """Delete the namings; the receiver records each removal with the person."""
        with transaction.atomic(), acting_as(request.user):
            super().delete_queryset(request, queryset)


@admin.register(DecisionRightEntry)
class DecisionRightEntryAdmin(_ReadOnlyAdmin):
    """Shows who granted or removed a right to decide, with filters."""

    shown_fields = (
        "__str__",
        "tool",
        "server_name",
        "tool_name",
        "group",
        "group_name",
        "actor",
    )

    actions = None
    list_display = (
        "__str__",
        "created_at",
        "kind",
        "granted",
        "server_name",
        "tool_name",
        "group_name",
        "level",
        "actor",
    )
    list_filter = ("kind", "granted", "created_at")
    list_select_related = ("actor",)


@admin.register(GroupMembershipEntry)
class GroupMembershipEntryAdmin(_ReadOnlyAdmin):
    """Shows who added a person to a group or removed them, with filters."""

    shown_fields = (
        "__str__",
        "person",
        "group",
        "group_name",
        "actor",
    )

    actions = None
    list_display = ("__str__", "created_at", "person", "group_name", "added", "actor")
    list_filter = ("added", "created_at")
    list_select_related = ("person", "actor")


@admin.register(PersonStatusEntry)
class PersonStatusEntryAdmin(_ReadOnlyAdmin):
    """Shows who set or cleared the superuser or active flag of a person."""

    shown_fields = (
        "__str__",
        "person",
        "actor",
    )

    actions = None
    list_display = ("__str__", "created_at", "person", "flag", "is_set", "actor")
    list_filter = ("flag", "is_set", "created_at")
    list_select_related = ("person", "actor")


@admin.register(TeamManagerEntry)
class TeamManagerEntryAdmin(_ReadOnlyAdmin):
    """Shows who named a manager of a team or removed them, with filters."""

    shown_fields = (
        "__str__",
        "group",
        "group_name",
        "person",
        "actor",
    )

    actions = None
    list_display = ("__str__", "created_at", "group_name", "person", "named", "actor")
    list_filter = ("named", "created_at")
    list_select_related = ("person", "actor")
