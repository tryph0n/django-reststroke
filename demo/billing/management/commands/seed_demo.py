from datetime import timedelta
from decimal import Decimal
from typing import Any

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from billing.models import Customer, Invoice
from billing.roles import BILLING_MANAGERS, SUPPORT

# A known password, the same for each demo user: the demo runs only on this
# machine (header of compose.yaml). It is not a secret.
PASSWORD = "demo"

# The groups of the demo: one group for each role (billing/roles.py).
GROUPS = (SUPPORT, BILLING_MANAGERS)

# The groups of each demo user.
USERS = {
    "alice": (SUPPORT,),
    "bob": (SUPPORT, BILLING_MANAGERS),
    "carol": (SUPPORT,),
    "dave": (BILLING_MANAGERS,),
}

# The account manager of each customer.
CUSTOMERS = {
    "Client A": "alice",
    "Client B": "alice",
    "Client C": "carol",
    "Client D": "bob",
}

# Number, customer, amount in euros, status, days from today to the due date,
# notes.
INVOICES = (
    (
        "F-2026-001",
        "Client A",
        Decimal("1200.00"),
        Invoice.Status.OPEN,
        30,
        "Livraison reçue avec dix jours de retard.",
    ),
    ("F-2026-002", "Client A", Decimal("450.00"), Invoice.Status.PAID, -15, ""),
    ("F-2026-003", "Client B", Decimal("2300.00"), Invoice.Status.OPEN, 45, ""),
    (
        "F-2026-004",
        "Client B",
        Decimal("180.00"),
        Invoice.Status.CANCELLED,
        10,
        "Annulée : commande passée deux fois.",
    ),
    ("F-2026-005", "Client C", Decimal("890.00"), Invoice.Status.OPEN, 20, ""),
    ("F-2026-006", "Client D", Decimal("3100.00"), Invoice.Status.OPEN, 60, ""),
)


class Command(BaseCommand):
    help = (
        "Crée les utilisateurs, les groupes, les clients et les factures de la "
        "démo. Une nouvelle exécution ne crée aucun doublon. Elle remet dans "
        "leur état initial le mot de passe, les groupes, le statut et les "
        "permissions de chaque utilisateur, les permissions des groupes, les "
        "chargés de clientèle et les factures."
    )

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        groups = {}
        for name in GROUPS:
            groups[name], _ = Group.objects.get_or_create(name=name)
            groups[name].permissions.clear()

        # One hash for all the users, because a password hash is slow on
        # purpose.
        password = make_password(PASSWORD)
        users = {}
        for username, group_names in USERS.items():
            # A new run also removes the rights that a demo session gave: a
            # superuser has every permission, so the scenarios would not check
            # its rights.
            user, _ = get_user_model().objects.update_or_create(
                username=username,
                defaults={
                    "password": password,
                    "is_active": True,
                    "is_staff": False,
                    "is_superuser": False,
                },
            )
            user.groups.set(groups[name] for name in group_names)
            user.user_permissions.clear()
            users[username] = user

        customers = {}
        for name, manager in CUSTOMERS.items():
            customers[name], _ = Customer.objects.update_or_create(
                name=name, defaults={"account_manager": users[manager]}
            )

        today = timezone.localdate()
        for number, customer, amount, status, due_in, notes in INVOICES:
            Invoice.objects.update_or_create(
                number=number,
                defaults={
                    "customer": customers[customer],
                    "amount": amount,
                    "status": status,
                    "due_date": today + timedelta(days=due_in),
                    "notes": notes,
                },
            )

        if options["verbosity"]:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Démo prête : {len(USERS)} utilisateurs (mot de passe : "
                    f"{PASSWORD}), {len(CUSTOMERS)} clients et {len(INVOICES)} "
                    "factures."
                )
            )
