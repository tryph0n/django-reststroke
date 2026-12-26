"""Factories of made-up users, customers and invoices for the demo.

They fill the admin lists with French data (Faker locale ``fr_FR``). The load of
the demo data (``billing/generated_data.py``) and tests use them. Every address
ends with ``.example``, a domain that RFC 2606 reserves: Faker has no say in the
domain, because a domain that it invents can belong to a real person.

A made-up user can sign in with no way: the password is unusable, and the user
has no admin access and no permission.
"""

from collections import OrderedDict
from datetime import date, timedelta
from decimal import Decimal

import factory
from django.conf import settings
from django.contrib.auth.hashers import UNUSABLE_PASSWORD_PREFIX
from django.utils.text import slugify

from billing.demo_data import COMPANY_DOMAIN
from billing.models import Customer, Invoice

LOCALE = "fr_FR"

# What a note of a made-up invoice says. A French apostrophe is U+2019.
NOTES = (
    "Paiement attendu à réception de la facture.",
    "Le client demande un échéancier en trois fois.",
    "Bon de commande joint à la facture.",
    "Facture envoyée à l’adresse du service comptable.",
    "Livraison partielle : le solde sera facturé plus tard.",
    "Remise commerciale de 5 % déjà déduite.",
    "Le client a signalé une erreur de TVA, corrigée sur cette facture.",
)

# The share of each status among the made-up invoices.
STATUS_WEIGHTS = OrderedDict(
    [
        (Invoice.Status.OPEN, 0.45),
        (Invoice.Status.PAID, 0.40),
        (Invoice.Status.CANCELLED, 0.15),
    ]
)


def typographic(text: str) -> str:
    """Return the text with the French apostrophe U+2019 in place of ``'``."""
    return text.replace("'", "\u2019")


class UserFactory(factory.django.DjangoModelFactory):
    """A user with no admin access, no permission and no way to sign in."""

    class Meta:
        model = settings.AUTH_USER_MODEL

    class Params:
        first = factory.Faker("first_name", locale=LOCALE)
        last = factory.Faker("last_name", locale=LOCALE)

    first_name = factory.LazyAttribute(lambda user: typographic(user.first))
    last_name = factory.LazyAttribute(lambda user: typographic(user.last))
    email = factory.LazyAttribute(
        lambda user: f"{slugify(user.first)}.{slugify(user.last)}{COMPANY_DOMAIN}"
    )
    password = UNUSABLE_PASSWORD_PREFIX
    is_active = True
    is_staff = False
    is_superuser = False


class CustomerFactory(factory.django.DjangoModelFactory):
    """A customer of a company name, with a billing address on ``.example``."""

    class Meta:
        model = Customer

    class Params:
        company = factory.Faker("company", locale=LOCALE)

    name = factory.LazyAttribute(lambda customer: typographic(customer.company))
    billing_email = factory.LazyAttribute(
        lambda customer: f"compta@{slugify(customer.company)}.example"
    )


class InvoiceFactory(factory.django.DjangoModelFactory):
    """An invoice: an open one is not late, so the late list of the demo is unchanged.

    Pass ``number``, ``customer`` and ``today``. A paid or cancelled invoice may
    be past due; an open one is due from tomorrow on.
    """

    class Meta:
        model = Invoice

    class Params:
        today = date(2000, 1, 1)
        days_ahead = factory.Faker("random_int", min=1, max=90)
        days_behind = factory.Faker("random_int", min=1, max=120)
        has_note = factory.Faker("boolean", chance_of_getting_true=30)
        note = factory.Faker("random_element", elements=NOTES)

    amount = factory.Faker(
        "pydecimal",
        left_digits=4,
        right_digits=2,
        positive=True,
        min_value=Decimal(20),
    )
    status = factory.Faker("random_element", elements=STATUS_WEIGHTS)
    due_date = factory.LazyAttribute(
        lambda invoice: (
            invoice.today
            + timedelta(
                days=invoice.days_ahead
                if invoice.status == Invoice.Status.OPEN
                else -invoice.days_behind
            )
        )
    )
    notes = factory.LazyAttribute(
        lambda invoice: invoice.note if invoice.has_note else ""
    )
