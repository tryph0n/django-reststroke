from django.contrib import admin
from django.db import models
from django.http import HttpRequest
from django.utils.safestring import SafeString

from reststroke.admin.base import (
    ShownStatusesMixin,
    _coded_label,
    _ReadOnlyAdmin,
    status_label,
)
from reststroke.models import (
    AuditEntry,
)
from reststroke.pages.reasons import reason_label


class ReasonCodeFilter(admin.SimpleListFilter):
    """Filters the audit entries on the stored reason code, shown by its label."""

    title = AuditEntry._meta.get_field("reason_code").verbose_name
    parameter_name = "reason_code"

    def lookups(
        self, request: HttpRequest, model_admin: admin.ModelAdmin
    ) -> list[tuple[str, str]]:
        """List the codes that the entries hold, ordered by label."""
        codes = (
            AuditEntry.objects.exclude(reason_code="")
            .order_by()
            .values_list("reason_code", flat=True)
            .distinct()
        )
        return sorted(
            ((code, reason_label(code)) for code in codes), key=lambda x: x[1]
        )

    def queryset(
        self, request: HttpRequest, queryset: models.QuerySet
    ) -> models.QuerySet:
        """Keep the entries that store the chosen code."""
        if self.value() is None:
            return queryset
        return queryset.filter(reason_code=self.value())


class NewStatusFilter(admin.SimpleListFilter):
    """Filters the audit entries on the stored new status, shown by its label."""

    title = AuditEntry._meta.get_field("new_status").verbose_name
    parameter_name = "new_status"

    def lookups(
        self, request: HttpRequest, model_admin: admin.ModelAdmin
    ) -> list[tuple[str, str]]:
        """List the statuses that the entries hold, ordered by label."""
        statuses = (
            AuditEntry.objects.order_by()
            .values_list("new_status", flat=True)
            .distinct()
        )
        return sorted(
            ((status, status_label(status)) for status in statuses),
            key=lambda x: x[1],
        )

    def queryset(
        self, request: HttpRequest, queryset: models.QuerySet
    ) -> models.QuerySet:
        """Keep the entries that store the chosen status."""
        if self.value() is None:
            return queryset
        return queryset.filter(new_status=self.value())


@admin.register(AuditEntry)
class AuditEntryAdmin(ShownStatusesMixin, _ReadOnlyAdmin):
    """Shows the audit entries, with filters. Nobody changes or deletes one."""

    shown_fields = (
        "call",
        "requester",
        "origin_reference",
        "actor",
        "person",
        "rule",
    )

    actions = None
    list_display = (
        "__str__",
        "created_at",
        "call",
        "requester",
        "origin_reference",
        "rights_class",
        "actor",
        "person",
        "rule",
        "rule_version",
        "shown_old_status",
        "shown_new_status",
        "shown_reason_code",
    )
    list_filter = (NewStatusFilter, ReasonCodeFilter, "rights_class", "created_at")
    list_select_related = ("call", "requester", "actor", "person")
    exclude = ("reason_code", "old_status", "new_status")
    readonly_fields = ("shown_old_status", "shown_new_status", "shown_reason_code")

    @admin.display(
        description=AuditEntry._meta.get_field("reason_code").verbose_name,
        ordering="reason_code",
    )
    def shown_reason_code(self, entry: AuditEntry) -> SafeString | str:
        """Return the label of the stored code of the entry."""
        return _coded_label(entry.reason_code)
