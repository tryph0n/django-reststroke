"""The email address is the sign-in field of a demo account (#478), and never blank (#479)."""

from io import StringIO

import pytest
from demo_users import person, superuser
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import Client
from django.urls import reverse

from reststroke.models import Call

pytestmark = pytest.mark.django_db

User = get_user_model()
PASSWORD = "a-long-password-7"
DEMO_ADDRESSES = (
    "alice@entreprise.example",
    "bob@entreprise.example",
    "carol@entreprise.example",
    "dave@entreprise.example",
)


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


@pytest.mark.parametrize("email", ["", "jane", "jane@", "not an@address.org"])
def test_the_add_page_refuses_a_value_that_is_not_an_address(admin_client, email):
    response = add_account(admin_client, email)

    assert response.status_code == 200
    assert response.context["adminform"].form.errors["email"]
    assert User.objects.count() == 1  # the admin only


def test_the_add_page_stores_the_address_in_lower_case(admin_client):
    response = add_account(admin_client, "Jane.Martin@Example.ORG")

    assert response.status_code == 302
    assert User.objects.get(email="jane.martin@example.org").pk


def test_the_change_page_refuses_a_value_that_is_not_an_address(admin_client):
    account = person("jane@example.org")

    response = change_account(admin_client, account, "jane")

    assert response.status_code == 200
    assert response.context["adminform"].form.errors["email"]
    account.refresh_from_db()
    assert account.email == "jane@example.org"


def test_the_change_page_stores_the_address_in_lower_case(admin_client):
    account = person("jane@example.org")

    response = change_account(admin_client, account, "Robert@Example.org")

    assert response.status_code == 302
    account.refresh_from_db()
    assert account.email == "robert@example.org"


def test_the_pages_refuse_an_address_that_another_account_has_in_another_case(
    admin_client,
):
    person("jane@example.org")
    other = person("mia@example.org")

    added = add_account(admin_client, "JANE@example.org")
    changed = change_account(admin_client, other, "Jane@example.org")

    assert added.status_code == changed.status_code == 200
    assert added.context["adminform"].form.errors["email"]
    assert changed.context["adminform"].form.errors["email"]
    assert User.objects.count() == 3  # the admin and the two accounts


def test_the_database_refuses_an_address_that_another_account_has_in_another_case():
    User.objects.create(email="jane@example.org")

    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create(email="Jane@Example.org")


@pytest.mark.parametrize("email", ["", "   "], ids=["empty", "spaces_only"])
@pytest.mark.parametrize(
    "save",
    [
        lambda email: User.objects.create(email=email),
        lambda email: User.objects.create_user(email),
    ],
    ids=["direct_save", "create_user"],
)
def test_the_database_refuses_an_empty_email_and_an_email_of_spaces_only(save, email):
    with pytest.raises(IntegrityError), transaction.atomic():
        save(email)

    assert not User.objects.exists()


def test_the_database_accepts_a_sign_in_value_that_is_not_an_address():
    User.objects.create(email="jane")

    assert User.objects.get(email="jane").pk


def test_createsuperuser_asks_again_until_it_gets_an_address(monkeypatch):
    prompts = []
    answers = iter(["", "jane", "Jane@Example.ORG"])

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
    account = User.objects.get(email="jane@example.org")
    assert account.is_superuser


def test_createsuperuser_with_a_value_that_is_not_an_address_creates_nothing(
    monkeypatch,
):
    monkeypatch.setenv("DJANGO_SUPERUSER_PASSWORD", PASSWORD)

    with pytest.raises(CommandError):
        call_command(
            "createsuperuser", interactive=False, email="jane", stdout=StringIO()
        )

    assert not User.objects.filter(email="jane").exists()


def migrated_back_to(name):
    """Undo the migrations after ``name``; afterwards, migrate to the latest."""
    node = ("accounts", name)
    executor = MigrationExecutor(connection)
    executor.migrate([node])
    yield executor.loader.project_state([node]).apps
    call_command("flush", interactive=False, verbosity=0)
    executor = MigrationExecutor(connection)
    executor.migrate(executor.loader.graph.leaf_nodes())


@pytest.fixture
def at_the_first_migration():
    yield from migrated_back_to("0001_initial")


@pytest.fixture
def at_the_sign_in_migration():
    yield from migrated_back_to("0002_email_as_sign_in")


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "emails",
    [["Jane@x.org", "jane@x.org"], ["", ""]],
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
    for number, email in enumerate(DEMO_ADDRESSES):
        old_user.objects.create(username=f"u{number}", email=email)
    pks = set(old_user.objects.values_list("pk", flat=True))

    MigrationExecutor(connection).migrate([("accounts", "0002_email_as_sign_in")])
    call_command("seed_demo", verbosity=0)

    assert set(User.objects.values_list("pk", flat=True)) == pks
    assert Call.objects.exists()
    assert {call.requester_id for call in Call.objects.all()} <= pks
    written = Call.objects.count()

    call_command("seed_demo", verbosity=0)

    assert Call.objects.count() == written


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("blank", ["", "  "], ids=["empty", "spaces_only"])
def test_the_migration_stops_on_a_blank_email_and_changes_nothing(
    at_the_sign_in_migration, blank
):
    old_user = at_the_sign_in_migration.get_model("accounts", "User")
    old_user.objects.create(email="jane@example.org")
    old_user.objects.create(email=blank)
    before = sorted(old_user.objects.values_list("pk", "email"))

    with pytest.raises(CommandError, match="docker compose down -v"):
        MigrationExecutor(connection).migrate([("accounts", "0003_email_not_blank")])

    assert sorted(old_user.objects.values_list("pk", "email")) == before
    applied = MigrationExecutor(connection).loader.applied_migrations
    assert ("accounts", "0003_email_not_blank") not in applied
