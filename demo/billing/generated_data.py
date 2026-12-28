"""The made-up users, customers and invoices that fill the admin lists.

The fixed records of ``billing/demo_data.py`` stay as they are: the scripted
agent, the gate configuration and the demo points use their names. The records
here have no role in a scenario:

- the made-up users manage only made-up customers, so each fixed user sees the
  same customers and invoices as before, except the billing managers, who see
  every customer;
- a made-up open invoice is due 30 to 60 days after the load, so for 30 days
  ``list_late_invoices`` gives each fixed user the same late invoices as before.
  The due dates count from the day of the load: they are the only values that
  change from one load to the next.
"""

import factory.random
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.utils import timezone

from billing.demo_data import SEED
from billing.factories import CustomerFactory, InvoiceFactory, UserFactory, locale
from billing.models import Customer, Invoice
from billing.roles import SUPPORT

USER_COUNT = 20
CUSTOMER_COUNT = 16
INVOICE_COUNT = 40

# The made-up invoices continue the numbers of the fixed ones (F-2026-001 to
# F-2026-010).
FIRST_INVOICE = 11


def _distinct(build, key, count):
    """Build until there are ``count`` values with a different ``key``."""
    built = {}
    while len(built) < count:
        item = build()
        built.setdefault(getattr(item, key), item)
    return list(built.values())


def load_generated() -> tuple[int, int, int]:
    """Write the made-up records, the same ones at each call but for the due dates.

    A second call updates the rows in place and adds none. The seed is loaded
    first, so the values do not depend on what the process generated before;
    only the due dates follow the day of the call. A made-up user keeps an
    unusable password, and a password that somebody gave one is taken away.
    The names and the notes follow the language of the start. Return the
    numbers of users, customers and invoices, the same in each language.
    """
    with factory.Faker.override_default_locale(locale()):
        return _load()


def _load() -> tuple[int, int, int]:
    factory.random.reseed_random(SEED)
    today = timezone.localdate()

    support = Group.objects.get(name=SUPPORT)
    users = []
    for made in _distinct(UserFactory.build, "email", USER_COUNT):
        fields = {
            "first_name": made.first_name,
            "last_name": made.last_name,
            "is_active": made.is_active,
            "is_staff": made.is_staff,
            "is_superuser": made.is_superuser,
        }
        user, _ = get_user_model().objects.update_or_create(
            email=made.email,
            defaults=fields,
            create_defaults={**fields, "password": made.password},
        )
        if user.has_usable_password():
            user.set_unusable_password()
            user.save(update_fields=["password"])
        user.groups.set([support])
        user.user_permissions.clear()
        users.append(user)

    customers = []
    for index, made in enumerate(
        _distinct(CustomerFactory.build, "name", CUSTOMER_COUNT)
    ):
        customer, _ = Customer.objects.update_or_create(
            name=made.name,
            defaults={
                "account_manager": users[index % len(users)],
                "billing_email": made.billing_email,
            },
        )
        customers.append(customer)

    for index in range(INVOICE_COUNT):
        made = InvoiceFactory.build(
            customer=customers[index % len(customers)], today=today
        )
        Invoice.objects.update_or_create(
            number=f"F-2026-{FIRST_INVOICE + index:03d}",
            defaults={
                "customer": made.customer,
                "amount": made.amount,
                "status": made.status,
                "due_date": made.due_date,
                "notes": made.notes,
            },
        )
    return len(users), len(customers), INVOICE_COUNT
