"""The sign-in page and the admin login take the address in any case (#488)."""

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth import aauthenticate, authenticate
from django.contrib.auth.models import Permission
from django.test import Client
from django.urls import reverse
from tools import person

pytestmark = pytest.mark.django_db


PASSWORD = "a-long-password-7"
SIGN_IN_ERROR = "Saisissez une adresse e-mail et un mot de passe valides."
ADMIN_ERROR = "Saisissez l'adresse e-mail et le mot de passe d'un compte autorisé."
SIGNS_IN = ["jane@example.org", "JANE@example.org", "Jane@Example.ORG"]

PAGE_REFUSALS = {
    "name that is not an address": ("jane", PASSWORD),
    "unknown address": ("nobody@example.org", PASSWORD),
    "wrong password": ("jane@example.org", "wrong"),
}
SIGNS_NOBODY_IN = {
    **PAGE_REFUSALS,
    "empty value": ("", PASSWORD),
    "address too long": (f"{'a' * 250}@example.org", PASSWORD),
}


@pytest.fixture
def accounts():
    person("jane@example.org", password=PASSWORD, is_staff=True)
    person("jane", password=PASSWORD, is_staff=True)
    person("sleeper@example.org", password=PASSWORD, is_staff=True, is_active=False)
    person("clerk@example.org", password=PASSWORD)


@pytest.mark.parametrize("typed", SIGNS_IN)
def test_the_backend_signs_in_the_address_in_any_case_on_both_paths(accounts, typed):
    assert authenticate(username=typed, password=PASSWORD).email == "jane@example.org"
    signed_in = async_to_sync(aauthenticate)(username=typed, password=PASSWORD)
    assert signed_in.email == "jane@example.org"


@pytest.mark.parametrize(
    ("username", "password"),
    [
        *SIGNS_NOBODY_IN.values(),
        ("sleeper@example.org", PASSWORD),
    ],
    ids=[*SIGNS_NOBODY_IN, "inactive account"],
)
def test_the_backend_signs_nobody_in_on_both_paths(accounts, username, password):
    assert authenticate(username=username, password=password) is None
    assert async_to_sync(aauthenticate)(username=username, password=password) is None


@pytest.mark.parametrize(
    ("url", "error"),
    [
        (reverse("login"), SIGN_IN_ERROR),
        (reverse("admin:login"), ADMIN_ERROR),
    ],
    ids=["sign-in page", "admin login"],
)
class TestBothPages:
    @pytest.mark.parametrize("typed", SIGNS_IN)
    def test_the_address_in_any_case_signs_in(self, accounts, url, error, typed):
        client = Client()

        response = client.post(url, {"username": typed, "password": PASSWORD})

        assert response.status_code == 302
        assert client.session["_auth_user_id"]

    @pytest.mark.parametrize(
        ("username", "password"),
        [*PAGE_REFUSALS.values(), ("sleeper@example.org", PASSWORD)],
        ids=[*PAGE_REFUSALS, "inactive account"],
    )
    def test_a_failed_sign_in_shows_the_error_in_french_and_signs_nobody_in(
        self, accounts, url, error, username, password
    ):
        client = Client()

        response = client.post(url, {"username": username, "password": password})

        assert response.status_code == 200
        assert "_auth_user_id" not in client.session
        message = response.context["form"].non_field_errors()[0]
        assert message == error
        assert "casse" not in message

    def test_an_empty_value_shows_a_required_field_error(self, accounts, url, error):
        client = Client()

        response = client.post(url, {"username": "", "password": PASSWORD})

        assert response.status_code == 200
        assert "_auth_user_id" not in client.session
        assert response.context["form"].errors["username"]


def test_the_admin_login_refuses_an_active_account_that_is_not_staff(accounts):
    client = Client()

    response = client.post(
        reverse("admin:login"), {"username": "clerk@example.org", "password": PASSWORD}
    )

    assert response.status_code == 200
    assert "_auth_user_id" not in client.session
    assert response.context["form"].non_field_errors()[0] == ADMIN_ERROR


def test_a_staff_user_who_is_not_a_superuser_opens_the_admin_page_that_a_permission_gives():
    staff = person("staff@example.org", password=PASSWORD, is_staff=True)
    staff.user_permissions.add(Permission.objects.get(codename="view_call"))
    client = Client()

    signed_in = client.post(
        reverse("admin:login"), {"username": "STAFF@example.org", "password": PASSWORD}
    )
    page = client.get(reverse("admin:reststroke_call_changelist"))

    assert signed_in.status_code == 302
    assert page.status_code == 200
