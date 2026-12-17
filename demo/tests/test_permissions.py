import pytest
from billing.models import Invoice
from django.contrib.auth import get_user_model
from django.core.management import call_command

# The invoices of the demo data (seed_demo): Alice manages the customers A and
# B, Carol C and Bob D.
INVOICES_OF_ALICE = {"F-2026-001", "F-2026-002", "F-2026-003", "F-2026-004"}
ALL_INVOICES = INVOICES_OF_ALICE | {"F-2026-005", "F-2026-006"}


@pytest.fixture(autouse=True)
def demo_data(db):
    call_command("seed_demo", verbosity=0)


def user(username):
    return get_user_model().objects.get(email=f"{username}@entreprise.example")


@pytest.mark.parametrize(
    ("username", "expected"),
    [("alice", INVOICES_OF_ALICE), ("bob", ALL_INVOICES), ("dave", ALL_INVOICES)],
)
def test_read_filter_returns_the_invoices_that_the_user_can_see(username, expected):
    visible = Invoice.objects.visible_to(user(username))
    assert set(visible.values_list("number", flat=True)) == expected


def test_carol_sees_no_invoice_of_a_customer_of_alice():
    visible = Invoice.objects.visible_to(user("carol"))
    assert not visible.filter(customer__account_manager=user("alice")).exists()
    assert set(visible.values_list("number", flat=True)) == {"F-2026-005"}
