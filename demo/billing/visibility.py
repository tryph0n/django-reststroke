"""Who can see the target of each demo tool that names an invoice.

``RESTSTROKE_TARGET_VISIBILITY`` in the settings points each of these tools to
``can_see_invoice()``.
"""

from django.contrib.auth.models import AbstractUser

from billing.models import Invoice


def can_see_invoice(user: AbstractUser, number: str) -> bool:
    """Return whether the user can see the invoice with this number.

    One query, with the read filter of the agent: an invoice that does not
    exist and one that the user cannot see take the same path.
    """
    return Invoice.objects.visible_to(user).filter(pk=number).exists()
