import io
from datetime import timedelta

import factory.random
import pytest
from billing.demo_data import CUSTOMERS, INVOICES, USERS
from billing.generated_data import (
    CUSTOMER_COUNT,
    INVOICE_COUNT,
    USER_COUNT,
)
from billing.models import Customer, Invoice
from billing.roles import SUPPORT
from demo_servers import late_invoices_for, names_for, running_tools
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db.models import F
from django.utils import timezone

pytestmark = pytest.mark.django_db(transaction=True)

FIXED_LATE = {
    "alice@entreprise.example": ["F-2026-007", "F-2026-009"],
    "bob@entreprise.example": [
        "F-2026-010",
        "F-2026-008",
        "F-2026-007",
        "F-2026-009",
    ],
    "carol@entreprise.example": ["F-2026-008"],
    "dave@entreprise.example": [
        "F-2026-010",
        "F-2026-008",
        "F-2026-007",
        "F-2026-009",
    ],
}


def seed(**options):
    call_command("seed_demo", verbosity=0, **options)


def made_users():
    return get_user_model().objects.exclude(email__in=USERS).order_by("email")


def made_customers():
    return Customer.objects.exclude(name__in=CUSTOMERS).order_by("name")


def made_invoices():
    numbers = [row[0] for row in INVOICES]
    return Invoice.objects.exclude(number__in=numbers).order_by("number")


def state():
    """The made-up rows, value for value, with their keys."""
    return {
        "users": list(
            made_users().values(
                "pk",
                "email",
                "first_name",
                "last_name",
                "password",
                "is_active",
                "is_staff",
                "is_superuser",
            )
        ),
        "customers": list(
            made_customers().values(
                "pk", "name", "billing_email", "account_manager__email"
            )
        ),
        "invoices": list(
            made_invoices().values(
                "number", "customer__name", "amount", "status", "due_date", "notes"
            )
        ),
    }


def test_the_load_adds_more_rows_than_the_fixed_records_in_french():
    seed()

    assert made_users().count() == USER_COUNT
    assert made_customers().count() == CUSTOMER_COUNT
    assert made_invoices().count() == INVOICE_COUNT
    assert get_user_model().objects.count() == len(USERS) + USER_COUNT
    notes = {invoice.notes for invoice in made_invoices()} - {""}
    assert "Paiement attendu à réception de la facture." in notes
    assert all("'" not in text for text in notes)


def test_a_second_load_gives_the_same_rows_value_for_value_and_adds_none():
    seed()
    first = state()
    # Another draw in the process must not change the next load.
    factory.random.randgen.random()

    seed()

    assert state() == first


def test_a_load_over_users_that_an_earlier_load_made_adds_the_missing_rows_only():
    seed()
    first = state()
    # Audit entries refuse the deletion of a user: only customers and invoices
    # can be missing.
    made_invoices().delete()
    made_customers().delete()

    seed()

    after = state()
    assert [row["pk"] for row in after["users"]] == [
        row["pk"] for row in first["users"]
    ]
    assert after["invoices"] == first["invoices"]
    assert [row["name"] for row in after["customers"]] == [
        row["name"] for row in first["customers"]
    ]


def test_the_made_up_data_stay_on_reserved_domains_with_the_french_apostrophe():
    seed()

    for user in made_users():
        assert user.email.endswith("@entreprise.example")
        assert "'" not in user.first_name + user.last_name
    for customer in made_customers():
        assert customer.billing_email.endswith(".example")
        assert "@" in customer.billing_email
        assert "'" not in customer.name


def test_a_load_takes_away_a_password_that_somebody_gave_to_a_made_up_user():
    seed()
    user = made_users().first()
    user.set_password("secret")
    user.save()

    seed()

    user.refresh_from_db()
    assert not user.has_usable_password()
    assert not user.check_password("secret")
    kept = user.password
    seed()
    assert made_users().get(pk=user.pk).password == kept


def test_a_made_up_user_cannot_sign_in_and_has_no_access():
    seed()

    for user in made_users():
        assert not user.has_usable_password()
        assert (user.is_active, user.is_staff, user.is_superuser) == (
            True,
            False,
            False,
        )
        assert list(user.groups.values_list("name", flat=True)) == [SUPPORT]
        assert not user.user_permissions.exists()


def test_a_made_up_open_invoice_is_due_30_to_60_days_after_the_load():
    seed()

    today = timezone.localdate()
    open_ones = made_invoices().filter(status=Invoice.Status.OPEN)
    assert open_ones.exists()
    days = {(invoice.due_date - today).days for invoice in open_ones}
    assert min(days) >= 30
    assert max(days) <= 60


def test_a_note_fits_the_status_of_its_invoice():
    seed()

    notes = {
        status: {i.notes for i in made_invoices().filter(status=status)} - {""}
        for status in Invoice.Status.values
    }
    assert notes["cancelled"]
    assert all(note.startswith("Annulée") for note in notes["cancelled"])
    assert notes["paid"]
    assert all(note.startswith(("Réglée", "Payée")) for note in notes["paid"])
    assert not any(
        note.startswith(("Annulée", "Réglée", "Payée")) for note in notes["open"]
    )


def test_the_invoices_and_customers_are_spread_evenly():
    seed()

    per_customer = [c.invoices.count() for c in made_customers()]
    assert max(per_customer) - min(per_customer) <= 1
    per_manager = [u.customers.count() for u in made_users()]
    assert max(per_manager) - min(per_manager) <= 1


def test_the_made_up_customers_belong_to_made_up_users():
    seed()

    assert not made_customers().filter(account_manager__email__in=USERS).exists()


def test_the_summary_line_counts_the_users_customers_and_invoices_of_the_load():
    out = io.StringIO()
    call_command("seed_demo", verbosity=1, stdout=out)

    line = out.getvalue()
    users = get_user_model().objects.count()
    assert f"{users} utilisateurs, dont {len(USERS)} avec le mot de passe demo" in line
    assert f"{Customer.objects.count()} clients" in line
    assert f"{Invoice.objects.count()} factures" in line


def test_the_fixed_requesters_list_the_customers_that_they_listed_before(monkeypatch):
    seed()

    with running_tools(monkeypatch) as server:
        assert names_for(server, "alice@entreprise.example") == ["Client A", "Client B"]
        assert names_for(server, "carol@entreprise.example") == ["Client C"]
        assert names_for(server, "bob@entreprise.example") == sorted(
            Customer.objects.values_list("name", flat=True)
        )


def test_the_fixed_users_get_the_same_late_invoices_until_30_days_after_the_load(
    monkeypatch,
):
    seed()
    made_invoices().update(due_date=F("due_date") - timedelta(days=30))

    with running_tools(monkeypatch) as server:
        for email, expected in FIXED_LATE.items():
            rows = late_invoices_for(server, email)
            assert [row["number"] for row in rows] == expected
