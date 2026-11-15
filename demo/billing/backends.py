"""The permission backend of the demo: the rights of each role on an invoice.

Without an object-permission backend, Django refuses every right on an object:
``ModelBackend`` checks only the permissions with no object. Source, Django
docs: "checking for object permissions will always return False".
https://docs.djangoproject.com/en/6.1/topics/auth/customizing/#handling-object-permissions
"""

from django.contrib.auth.backends import BaseBackend
from django.contrib.auth.models import AbstractUser, AnonymousUser
from django.db import models

from billing.models import Invoice
from billing.roles import BILLING_MANAGERS, SUPPORT, roles_of


class InvoicePermissionBackend(BaseBackend):
    """Give the rights of the roles of the demo on one invoice.

    The rights come from the groups of the user, so this backend answers
    through ``get_group_permissions()``: the ``has_perm()`` and ``ahas_perm()``
    of ``BaseBackend`` both use it. For a call with no object, as the admin
    makes, it gives nothing: ``ModelBackend`` answers, from the permissions in
    the database. Each call reads the groups and the invoice again from the
    database, so a lost role or a new account manager counts at once.
    """

    def get_group_permissions(
        self, user_obj: AbstractUser | AnonymousUser, obj: models.Model | None = None
    ) -> set[str]:
        # The has_perm() of the user checks is_active only for a superuser:
        # for the other users, each backend checks it.
        if not isinstance(obj, Invoice) or not user_obj.is_active:
            return set()
        roles = roles_of(user_obj)
        invoice = Invoice.objects.filter(pk=obj.pk)
        perms = set()
        if (
            SUPPORT in roles
            and invoice.filter(customer__account_manager=user_obj).exists()
        ):
            perms.add("billing.add_creditnote")
        # A cancelled invoice is owed by nobody, so no credit note on it can
        # be approved. With this rule, the right to approve depends on the
        # target, and the tests of each decision path can prove the check on
        # the object.
        if (
            BILLING_MANAGERS in roles
            and invoice.exclude(status=Invoice.Status.CANCELLED).exists()
        ):
            perms.add("billing.approve_creditnote")
        return perms
