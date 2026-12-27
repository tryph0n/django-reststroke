import pytest
from billing.models import Customer, Invoice
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client
from django.urls import reverse

# The invoices of the demo data (seed_demo): alice@entreprise.example manages the
# customers A and B, carol@entreprise.example C and bob@entreprise.example D.
INVOICES_OF_THE_REQUESTER = {
    "F-2026-001",
    "F-2026-002",
    "F-2026-003",
    "F-2026-004",
    "F-2026-007",
    "F-2026-009",
}
INVOICES_OF_CAROL = {"F-2026-005", "F-2026-008"}
ALL_INVOICES = (
    INVOICES_OF_THE_REQUESTER | INVOICES_OF_CAROL | {"F-2026-006", "F-2026-010"}
)


@pytest.fixture(autouse=True)
def demo_data(db):
    call_command("seed_demo", verbosity=0)


def user(username):
    return get_user_model().objects.get(email=username)


@pytest.mark.parametrize(
    ("username", "expected"),
    [
        ("alice@entreprise.example", INVOICES_OF_THE_REQUESTER),
    ],
)
def test_read_filter_returns_the_invoices_that_the_user_can_see(username, expected):
    visible = Invoice.objects.visible_to(user(username))
    assert set(visible.values_list("number", flat=True)) == expected


@pytest.mark.parametrize(
    "username", ["bob@entreprise.example", "dave@entreprise.example"]
)
def test_a_billing_manager_sees_every_invoice_of_the_load(username):
    visible = set(
        Invoice.objects.visible_to(user(username)).values_list("number", flat=True)
    )

    assert visible == set(Invoice.objects.values_list("number", flat=True))
    assert visible > ALL_INVOICES


def test_another_support_agent_sees_no_invoice_of_a_customer_of_the_requester():
    visible = Invoice.objects.visible_to(user("carol@entreprise.example"))
    assert not visible.filter(
        customer__account_manager=user("alice@entreprise.example")
    ).exists()
    assert set(visible.values_list("number", flat=True)) == INVOICES_OF_CAROL


ADMIN_FORM = {
    "name": "Renamed",
    "account_manager": "",
    "billing_email": "new@client-c.example",
}


def test_a_billing_manager_changes_the_address_of_a_customer_and_no_other_field():
    customer = Customer.objects.get(name="Client C")
    before = (customer.name, customer.account_manager_id)
    client = Client()
    client.force_login(user("dave@entreprise.example"))
    url = reverse("admin:billing_customer_change", args=[customer.pk])

    page = client.get(url)
    posted = client.post(url, ADMIN_FORM)

    customer.refresh_from_db()
    assert page.status_code == 200
    assert posted.status_code == 302
    assert customer.billing_email == "new@client-c.example"
    assert (customer.name, customer.account_manager_id) == before


def test_a_superuser_adds_a_customer_with_a_name_and_an_account_manager():
    manager = user("alice@entreprise.example")
    client = Client()
    client.force_login(
        get_user_model().objects.create_superuser("root@entreprise.example", "x")
    )
    url = reverse("admin:billing_customer_add")

    posted = client.post(
        url,
        {
            "name": "Client Z",
            "account_manager": manager.pk,
            "billing_email": "z@client-z.example",
        },
    )

    customer = Customer.objects.get(name="Client Z")
    assert posted.status_code == 302
    assert customer.account_manager == manager
