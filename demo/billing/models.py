"""The billing back office of the demo.

Its texts are written in English and translated in ``locale/``, and the data
follow the language of the demo. The tests of reststroke use two kinds of
target: ``Customer`` has an integer primary key,
and ``Invoice`` has its number as primary key.
"""

from django.conf import settings
from django.contrib.auth.models import AbstractUser, AnonymousUser
from django.db import models
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from billing.roles import BILLING_MANAGERS, SUPPORT, roles_of


class Customer(models.Model):
    """A customer, and the support user in charge of it."""

    name = models.CharField(_("name"), max_length=100, unique=True)
    account_manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="customers",
        verbose_name=_("account manager"),
    )
    billing_email = models.EmailField(_("billing address"), blank=True)

    class Meta:
        ordering = ("name",)
        verbose_name = _("customer")
        verbose_name_plural = _("customers")

    def __str__(self) -> str:
        return self.name


class InvoiceQuerySet(models.QuerySet):
    """The invoices, with the read filter of the demo."""

    def visible_to(self, user: AbstractUser | AnonymousUser) -> "InvoiceQuerySet":
        """Return the invoices that the user can see.

        The target check (``billing.visibility``) and the tests use this filter.
        The tool server has its own SQL for the same rule
        (``demo_tools/server.py``), which must stay in step with it. A billing
        manager sees every invoice, because they decide the credit notes. A
        support member sees the invoices of the customers that they manage. The
        roles add up. An inactive user sees none.
        """
        if not user.is_active:
            return self.none()
        roles = roles_of(user)
        # Django gives every permission to an active superuser.
        if user.is_superuser or BILLING_MANAGERS in roles:
            return self.all()
        if SUPPORT in roles:
            return self.filter(customer__account_manager=user)
        return self.none()


class Invoice(models.Model):
    """An invoice of a customer."""

    class Status(models.TextChoices):
        OPEN = "open", _("Open")
        PAID = "paid", _("Paid")
        CANCELLED = "cancelled", _("Cancelled")

    number = models.CharField(_("number"), max_length=20, primary_key=True)
    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="invoices",
        verbose_name=_("customer"),
    )
    amount = models.DecimalField(_("amount (€)"), max_digits=10, decimal_places=2)
    status = models.CharField(
        _("status"), max_length=10, choices=Status, default=Status.OPEN
    )
    due_date = models.DateField(_("due date"))
    notes = models.TextField(_("notes"), blank=True)
    updated_at = models.DateTimeField(_("modified on"), auto_now=True)

    objects = InvoiceQuerySet.as_manager()

    class Meta:
        ordering = ("number",)
        verbose_name = _("invoice")
        verbose_name_plural = _("invoices")

    def __str__(self) -> str:
        return self.number


class CreditNote(models.Model):
    """A credit note on an invoice: money given back to the customer."""

    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.PROTECT,
        related_name="credit_notes",
        verbose_name=_("invoice"),
    )
    amount = models.DecimalField(_("amount (€)"), max_digits=10, decimal_places=2)
    reason = models.TextField(_("reason"))
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        verbose_name=_("created by"),
    )
    created_at = models.DateTimeField(_("created on"), auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        verbose_name = _("credit note")
        verbose_name_plural = _("credit notes")

    def __str__(self) -> str:
        return gettext("Credit note no. %(number)s on invoice %(invoice)s") % {
            "number": self.pk,
            "invoice": self.invoice_id,
        }


class Reminder(models.Model):
    """A reminder of a late invoice, sent to the address of its customer."""

    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.PROTECT,
        related_name="reminders",
        verbose_name=_("invoice"),
    )
    sent_at = models.DateTimeField(_("sent on"))

    class Meta:
        ordering = ("-sent_at",)
        verbose_name = _("reminder")
        verbose_name_plural = _("reminders")

    def __str__(self) -> str:
        return gettext("Reminder of invoice %(invoice)s") % {"invoice": self.invoice_id}
