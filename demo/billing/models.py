"""The billing back office of the demo.

The demo is for France, so its texts are written in French. The tests of
reststroke use two kinds of target: ``Customer`` has an integer primary key,
and ``Invoice`` has its number as primary key.
"""

from django.conf import settings
from django.contrib.auth.models import AbstractUser, AnonymousUser
from django.db import models

from billing.roles import BILLING_MANAGERS, SUPPORT, roles_of


class Customer(models.Model):
    """A customer, and the support user in charge of it."""

    name = models.CharField("nom", max_length=100, unique=True)
    account_manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="customers",
        verbose_name="chargé de clientèle",
    )
    billing_email = models.EmailField("adresse de facturation", blank=True)
    checked_billing_email = models.EmailField(
        "dernière adresse vérifiée",
        blank=True,
        help_text="La dernière adresse de facturation qu'une personne a vérifiée.",
    )

    class Meta:
        ordering = ("name",)
        verbose_name = "client"
        verbose_name_plural = "clients"

    def __str__(self) -> str:
        return self.name


class InvoiceQuerySet(models.QuerySet):
    """The invoices, with the read filter of the demo."""

    def visible_to(self, user: AbstractUser | AnonymousUser) -> "InvoiceQuerySet":
        """Return the invoices that the user can see.

        The read tools of the agent use this filter, so that the agent finds
        only what the requester can see. A billing manager sees every invoice,
        because they decide the credit notes. A support member sees the
        invoices of the customers that they manage. The roles add up. An
        inactive user sees none.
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
        OPEN = "open", "Ouverte"
        PAID = "paid", "Payée"
        CANCELLED = "cancelled", "Annulée"

    number = models.CharField("numéro", max_length=20, primary_key=True)
    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="invoices",
        verbose_name="client",
    )
    amount = models.DecimalField("montant (€)", max_digits=10, decimal_places=2)
    status = models.CharField(
        "statut", max_length=10, choices=Status, default=Status.OPEN
    )
    due_date = models.DateField("échéance")
    notes = models.TextField("notes", blank=True)
    updated_at = models.DateTimeField("modifiée le", auto_now=True)

    objects = InvoiceQuerySet.as_manager()

    class Meta:
        ordering = ("number",)
        verbose_name = "facture"
        verbose_name_plural = "factures"

    def __str__(self) -> str:
        return self.number


class CreditNote(models.Model):
    """A credit note on an invoice: money given back to the customer."""

    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.PROTECT,
        related_name="credit_notes",
        verbose_name="facture",
    )
    amount = models.DecimalField("montant (€)", max_digits=10, decimal_places=2)
    reason = models.TextField("motif")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        verbose_name="créé par",
    )
    created_at = models.DateTimeField("créé le", auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        verbose_name = "avoir"
        verbose_name_plural = "avoirs"

    def __str__(self) -> str:
        return f"Avoir n° {self.pk} sur la facture {self.invoice_id}"


class Reminder(models.Model):
    """A reminder of a late invoice, sent to the address of its customer."""

    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.PROTECT,
        related_name="reminders",
        verbose_name="facture",
    )
    sent_at = models.DateTimeField("envoyée le")

    class Meta:
        ordering = ("-sent_at",)
        verbose_name = "relance"
        verbose_name_plural = "relances"

    def __str__(self) -> str:
        return f"Relance de la facture {self.invoice_id}"
