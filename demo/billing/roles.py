"""The roles of the demo.

A role is a Django group, and a user can have several roles. ``seed_demo``
creates the groups and gives them the reststroke permissions of the demo admin.
The rights of each role on an invoice stay in ``billing/backends.py``, and the
invoices that each role sees are in ``InvoiceQuerySet.visible_to()``.
"""

from django.contrib.auth.models import AbstractUser

# Requests a credit note on an invoice of a customer that the user manages.
SUPPORT = "support"

# Approves the credit notes.
BILLING_MANAGERS = "billing_managers"


def roles_of(user: AbstractUser) -> set[str]:
    """Return the roles of the user, read from the database at each call.

    No cache: a role that the user loses counts at once.
    """
    return set(user.groups.values_list("name", flat=True))
