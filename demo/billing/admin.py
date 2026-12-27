from django.contrib import admin
from django.http import HttpRequest

from billing.models import CreditNote, Customer, Invoice, Reminder


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("name", "account_manager", "billing_email")
    list_select_related = ("account_manager",)
    search_fields = ("name",)

    def get_readonly_fields(
        self, request: HttpRequest, obj: Customer | None = None
    ) -> tuple[str, ...]:
        # A billing manager puts a checked address back after they took a
        # reminder over, and the account manager decides which invoices a
        # support member sees: the page of a customer changes the address and
        # no other field.
        return () if obj is None else ("name", "account_manager")


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ("number", "customer", "amount", "status", "due_date")
    list_filter = ("status", "customer")
    list_select_related = ("customer",)
    search_fields = ("number", "customer__name")

    def get_readonly_fields(
        self, request: HttpRequest, obj: Invoice | None = None
    ) -> tuple[str, ...]:
        # The number is the primary key: a changed number would save a new
        # invoice and keep the old one.
        return ("updated_at",) if obj is None else ("number", "updated_at")


@admin.register(CreditNote)
class CreditNoteAdmin(admin.ModelAdmin):
    list_display = ("__str__", "invoice", "amount", "created_by", "created_at")
    list_select_related = ("invoice", "created_by")
    readonly_fields = ("created_at",)


@admin.register(Reminder)
class ReminderAdmin(admin.ModelAdmin):
    list_display = ("__str__", "invoice", "sent_at")
    list_select_related = ("invoice",)
