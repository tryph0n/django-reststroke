"""Factories of made-up users, customers and invoices for the demo.

They fill the admin lists with names and notes in the language of the demo
(Faker locale ``fr_FR`` or ``en_GB``). The load of
the demo data (``billing/generated_data.py``) and tests use them. Every address
ends with ``.example``, a domain that RFC 2606 reserves: Faker has no say in the
domain, because a domain that it invents can belong to a real person.

A made-up user cannot sign in: the password is unusable, and the user has no
admin access and no permission.

The due dates count from the ``today`` that the caller gives. An open invoice is
due 30 to 60 days later, a usual payment term in France: it is not late for a
month after the load.
"""

from collections import OrderedDict
from datetime import date, timedelta
from decimal import Decimal

import factory
from demo_language import language, pgettext
from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.utils.text import slugify

from billing.demo_data import COMPANY_DOMAIN, cancelled_twice_note
from billing.models import Customer, Invoice

LOCALES = {"fr": "fr_FR", "en": "en_GB"}


def locale() -> str:
    """Return the Faker locale of the language of the start."""
    return LOCALES[language()]


def notes(status: str) -> tuple[str, ...]:
    """Return what a note of a made-up invoice says for a status."""
    return {
        Invoice.Status.OPEN: (
            pgettext("stored text", "The customer asks to pay in three instalments."),
            pgettext("stored text", "Purchase order attached to the invoice."),
            pgettext("stored text", "Invoice sent to accounts."),
            pgettext("stored text", "Payment expected on receipt of the invoice."),
        ),
        Invoice.Status.PAID: (
            pgettext("stored text", "Paid by bank transfer."),
            pgettext("stored text", "Paid by cheque, cashed the same day."),
            pgettext(
                "stored text", "Paid in two instalments; the balance has been received."
            ),
        ),
        Invoice.Status.CANCELLED: (
            pgettext("stored text", "Cancelled at the request of the customer."),
            cancelled_twice_note(),
            pgettext(
                "stored text", "Cancelled: a VAT error meant the invoice was redone."
            ),
        ),
    }[status]


# The share of each status among the made-up invoices.
STATUS_WEIGHTS = OrderedDict(
    [
        (Invoice.Status.OPEN, 0.45),
        (Invoice.Status.PAID, 0.40),
        (Invoice.Status.CANCELLED, 0.15),
    ]
)


def typographic(text: str) -> str:
    """Return the text with the French apostrophe U+2019 in place of ``'``.

    An English text keeps the straight one, as in O'Brien.
    """
    if language() == "en":
        return text
    return text.replace("'", "\u2019")


class UserFactory(factory.django.DjangoModelFactory):
    """A user with no admin access, no permission and an unusable password.

    The password is the one that Django makes for an unusable password, with
    its random suffix.
    """

    class Meta:
        model = settings.AUTH_USER_MODEL

    class Params:
        first = factory.Faker("first_name")
        last = factory.Faker("last_name")

    first_name = factory.LazyAttribute(lambda user: typographic(user.first))
    last_name = factory.LazyAttribute(lambda user: typographic(user.last))
    email = factory.LazyAttribute(
        lambda user: f"{slugify(user.first)}.{slugify(user.last)}{COMPANY_DOMAIN}"
    )
    password = factory.LazyFunction(lambda: make_password(None))
    is_active = True
    is_staff = False
    is_superuser = False


class CustomerFactory(factory.django.DjangoModelFactory):
    """A customer of a company name, with a billing address on ``.example``."""

    class Meta:
        model = Customer

    class Params:
        company = factory.Faker("company")

    name = factory.LazyAttribute(lambda customer: typographic(customer.company))
    billing_email = factory.LazyAttribute(
        lambda customer: f"contact@{slugify(customer.company)}.example"
    )


class InvoiceFactory(factory.django.DjangoModelFactory):
    """An invoice whose note fits its status.

    Pass ``number``, ``customer`` and ``today``. An open invoice is due 30 to 60
    days after ``today``, so it is not late for 30 days: the late list of the
    demo users stays the same for that time. A paid or cancelled invoice may be
    past due.
    """

    class Meta:
        model = Invoice

    class Params:
        today = date(2000, 1, 1)
        days_ahead = factory.Faker("random_int", min=30, max=60)
        days_behind = factory.Faker("random_int", min=1, max=120)
        has_note = factory.Faker("boolean", chance_of_getting_true=30)
        note_choice = factory.Faker("random_int", min=0, max=99)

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
        lambda invoice: (
            notes(invoice.status)[invoice.note_choice % len(notes(invoice.status))]
            if invoice.has_note
            else ""
        )
    )
