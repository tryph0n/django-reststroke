import os
import re
from typing import Any

from demo_tools import DB_ROLE
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

ROLE_PATTERN = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


class Command(BaseCommand):
    help = (
        "Crée le compte de base de données des outils de la démo, avec les "
        "seuls droits dont ils ont besoin. Le mot de passe vient de la "
        "variable d'environnement DEMO_TOOLS_DB_PASSWORD. Une nouvelle "
        "exécution remet le mot de passe et les droits."
    )

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--role", default=DB_ROLE)

    def handle(self, *args: Any, **options: Any) -> None:
        role = options["role"]
        if not ROLE_PATTERN.match(role):
            raise CommandError(f"Nom de compte invalide : {role}")
        password = os.environ.get("DEMO_TOOLS_DB_PASSWORD", "")
        if not password:
            raise CommandError("DEMO_TOOLS_DB_PASSWORD est vide ou absente.")
        name = connection.ops.quote_name(role)
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [role])
            if cursor.fetchone() is None:
                cursor.execute(f"CREATE ROLE {name}")
            cursor.execute(f"ALTER ROLE {name} LOGIN PASSWORD %s", [password])
            cursor.execute(f"GRANT USAGE ON SCHEMA public TO {name}")
            cursor.execute(
                f"GRANT SELECT (id, name, account_manager_id, billing_email) "
                f"ON billing_customer TO {name}"
            )
            cursor.execute(
                f"GRANT SELECT (id, email, is_active, is_superuser) ON accounts_user TO {name}"
            )
            cursor.execute(
                f"GRANT SELECT (user_id, group_id) ON accounts_user_groups TO {name}"
            )
            cursor.execute(f"GRANT SELECT (id, name) ON auth_group TO {name}")
            cursor.execute(
                "GRANT SELECT (number, notes, customer_id, amount, status, due_date) "
                f"ON billing_invoice TO {name}"
            )
            cursor.execute(
                f"GRANT SELECT (invoice_id, sent_at) ON billing_reminder TO {name}"
            )
            cursor.execute(
                f"GRANT INSERT (invoice_id, sent_at) ON billing_reminder TO {name}"
            )
            cursor.execute(
                "GRANT INSERT (invoice_id, amount, reason, created_at), "
                f"SELECT (id) ON billing_creditnote TO {name}"
            )
        self.stdout.write(f"Compte {role} prêt.")
