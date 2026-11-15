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
    return get_user_model().objects.get(username=username)


def invoice(number):
    return Invoice.objects.get(number=number)


@pytest.mark.parametrize(
    ("username", "number", "expected"),
    [
        ("alice", "F-2026-001", True),  # Client A
        ("alice", "F-2026-005", False),  # Client C, managed by Carol
        ("carol", "F-2026-005", True),
        ("bob", "F-2026-006", True),  # Client D; Bob has both roles
        ("dave", "F-2026-006", False),  # billing manager, not support
    ],
)
def test_support_member_requests_a_credit_note_for_their_customers(
    username, number, expected
):
    allowed = user(username).has_perm("billing.add_creditnote", invoice(number))
    assert allowed is expected


def test_account_manager_without_the_support_role_requests_nothing():
    alice = user("alice")
    alice.groups.clear()
    assert not alice.has_perm("billing.add_creditnote", invoice("F-2026-001"))


@pytest.mark.parametrize(
    ("username", "expected"), [("alice", False), ("bob", True), ("dave", True)]
)
def test_billing_manager_approves_a_credit_note(username, expected):
    target = invoice("F-2026-001")
    assert user(username).has_perm("billing.approve_creditnote", target) is expected


def test_approver_with_the_right_on_one_target_does_not_have_it_on_another():
    dave = user("dave")
    assert dave.has_perm("billing.approve_creditnote", invoice("F-2026-001"))
    # F-2026-004 is cancelled.
    assert not dave.has_perm("billing.approve_creditnote", invoice("F-2026-004"))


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
