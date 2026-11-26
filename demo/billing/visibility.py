"""Who can see the target of each demo tool that names an invoice.

``RESTSTROKE_TARGET_VISIBILITY`` in the settings points each of these tools to
``can_see_invoice()``.
"""

from django.contrib.auth.models import AbstractUser

from billing.models import Invoice


def can_see_invoice(user: AbstractUser, number: str) -> bool | None:
    """Return True if the user sees the invoice, False if not, None if it is missing.

    Both queries always run, in the same order, so an invoice that does not
    exist and one that the user cannot see take the same time: the timing must
    not show that an invoice exists.
    """
    exists = Invoice.objects.filter(pk=number).exists()
    visible = Invoice.objects.visible_to(user).filter(pk=number).exists()
    return visible if exists else None
