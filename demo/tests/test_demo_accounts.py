"""The email address is the sign-in field of a demo account (#478)."""

from io import StringIO

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import Client
from django.urls import reverse
from tools import person, superuser

from reststroke.models import Call

pytestmark = pytest.mark.django_db

User = get_user_model()
PASSWORD = "a-long-password-7"


class Terminal:
    """A standard input that ``createsuperuser`` takes for a terminal."""

    def isatty(self):
        return True


@pytest.fixture
def admin_client():
    client = Client()
    client.force_login(superuser("admin"))
    return client


def add_account(admin_client, email):
    return admin_client.post(
        reverse("admin:accounts_user_add"),
        {
            "email": email,
            "usable_password": "true",
            "password1": PASSWORD,
            "password2": PASSWORD,
        },
    )


def change_account(admin_client, user, email):
    return admin_client.post(
        reverse("admin:accounts_user_change", args=[user.pk]),
        {
            "email": email,
            "is_active": "on",
            "date_joined_0": "2026-01-01",
            "date_joined_1": "00:00:00",
        },
    )


def test_the_demo_user_model_signs_in_with_the_email_and_has_no_user_name():
    assert User.USERNAME_FIELD == "email"
    assert User.REQUIRED_FIELDS == []
    assert "username" not in {field.name for field in User._meta.get_fields()}


@pytest.mark.parametrize("email", ["", "bob", "bob@", "not an@address.org"])
def test_the_add_page_refuses_a_value_that_is_not_an_address(admin_client, email):
    response = add_account(admin_client, email)

    assert response.status_code == 200
    assert response.context["adminform"].form.errors["email"]
    assert User.objects.count() == 1  # the admin only


def test_the_add_page_stores_the_address_in_lower_case(admin_client):
    response = add_account(admin_client, "Bob.Martin@Example.ORG")

    assert response.status_code == 302
    assert User.objects.get(email="bob.martin@example.org").pk


def test_the_change_page_refuses_a_value_that_is_not_an_address(admin_client):
    account = person("bob@example.org")

    response = change_account(admin_client, account, "bob")

    assert response.status_code == 200
    assert response.context["adminform"].form.errors["email"]
    account.refresh_from_db()
    assert account.email == "bob@example.org"


def test_the_change_page_stores_the_address_in_lower_case(admin_client):
    account = person("bob@example.org")

    response = change_account(admin_client, account, "Robert@Example.org")

    assert response.status_code == 302
    account.refresh_from_db()
    assert account.email == "robert@example.org"


def test_the_pages_refuse_an_address_that_another_account_has_in_another_case(
    admin_client,
):
    person("bob@example.org")
    other = person("carol@example.org")

    added = add_account(admin_client, "BOB@example.org")
    changed = change_account(admin_client, other, "Bob@example.org")

    assert added.status_code == changed.status_code == 200
    assert added.context["adminform"].form.errors["email"]
    assert changed.context["adminform"].form.errors["email"]
    assert User.objects.count() == 3  # the admin and the two accounts


def test_the_database_refuses_an_address_that_another_account_has_in_another_case():
    User.objects.create(email="bob@example.org")

    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create(email="Bob@Example.org")


def test_the_database_accepts_a_sign_in_value_that_is_not_an_address():
    User.objects.create(email="bob")

    assert User.objects.get(email="bob").pk


def test_createsuperuser_asks_again_until_it_gets_an_address(monkeypatch):
    prompts = []
    answers = iter(["", "bob", "Bob@Example.ORG"])

    def ask(prompt):
        prompts.append(prompt)
        return next(answers)

    monkeypatch.setattr("builtins.input", ask)
    monkeypatch.setattr(
        "django.contrib.auth.management.commands.createsuperuser.getpass.getpass",
        lambda prompt="": PASSWORD,
    )

    call_command("createsuperuser", stdin=Terminal(), stdout=StringIO())

    assert len(prompts) == 3
    assert prompts[0].startswith("Adresse e-mail")
    account = User.objects.get(email="bob@example.org")
    assert account.is_superuser


def test_createsuperuser_with_a_value_that_is_not_an_address_creates_nothing(
    monkeypatch,
):
    monkeypatch.setenv("DJANGO_SUPERUSER_PASSWORD", PASSWORD)

    with pytest.raises(CommandError):
        call_command(
            "createsuperuser", interactive=False, email="bob", stdout=StringIO()
        )

    assert not User.objects.filter(email="bob").exists()


@pytest.fixture
def at_the_first_migration():
    """Undo the migration of the sign-in field; afterwards, migrate to the latest."""
    executor = MigrationExecutor(connection)
    executor.migrate([("accounts", "0001_initial")])
    yield executor.loader.project_state([("accounts", "0001_initial")]).apps
    call_command("flush", interactive=False, verbosity=0)
    executor = MigrationExecutor(connection)
    executor.migrate(executor.loader.graph.leaf_nodes())


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "emails",
    [["Bob@x.org", "bob@x.org"], ["", ""]],
    ids=["same_in_two_cases", "two_empty"],
)
def test_the_migration_stops_on_emails_that_are_the_same_in_any_case_and_changes_nothing(
    at_the_first_migration, emails
):
    old_user = at_the_first_migration.get_model("accounts", "User")
    for number, email in enumerate(emails):
        old_user.objects.create(username=f"u{number}", email=email)

    with pytest.raises(CommandError, match="compte"):
        MigrationExecutor(connection).migrate([("accounts", "0002_email_as_sign_in")])

    assert sorted(old_user.objects.values_list("email", flat=True)) == sorted(emails)
    applied = MigrationExecutor(connection).loader.applied_migrations
    assert ("accounts", "0002_email_as_sign_in") not in applied


@pytest.mark.django_db(transaction=True)
def test_a_database_seeded_before_keeps_its_accounts_and_the_history_persons(
    at_the_first_migration,
):
    old_user = at_the_first_migration.get_model("accounts", "User")
    for name in ("alice", "bob", "carol", "dave"):
        old_user.objects.create(username=name, email=f"{name}@entreprise.example")
    pks = set(old_user.objects.values_list("pk", flat=True))

    MigrationExecutor(connection).migrate([("accounts", "0002_email_as_sign_in")])
    call_command("seed_demo", verbosity=0)

    assert set(User.objects.values_list("pk", flat=True)) == pks
    assert Call.objects.exists()
    assert {call.requester_id for call in Call.objects.all()} <= pks
    written = Call.objects.count()

    call_command("seed_demo", verbosity=0)

    assert Call.objects.count() == written
