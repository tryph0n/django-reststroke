"""The sign-in page and the admin login take the address in any case (#488)."""

import pytest
from asgiref.sync import async_to_sync
from demo_users import person
from django.contrib.auth import aauthenticate, authenticate
from django.contrib.auth.models import Permission
from django.test import Client
from django.urls import reverse

pytestmark = pytest.mark.django_db

PASSWORD = "a-long-password-7"
SIGN_IN_ERROR = "Saisissez une adresse e-mail et un mot de passe valides."
ADMIN_ERROR = "Saisissez l'adresse e-mail et le mot de passe d'un compte autorisé."

SIGNS_NOBODY_IN = {
    "name that is not an address": ("jane", PASSWORD),
    "unknown address": ("nobody@example.org", PASSWORD),
    "empty value": ("", PASSWORD),
    "wrong password": ("jane@example.org", "wrong"),
    "inactive account": ("sleeper@example.org", PASSWORD),
}


@pytest.fixture
def accounts():
    person("jane@example.org", password=PASSWORD, is_staff=True)
    person("jane", password=PASSWORD, is_staff=True)
    person("sleeper@example.org", password=PASSWORD, is_staff=True, is_active=False)
    person("clerk@example.org", password=PASSWORD)


def test_the_backend_signs_in_the_address_in_any_case_on_both_paths(accounts):
    typed = "Jane@Example.ORG"

    assert authenticate(username=typed, password=PASSWORD).email == "jane@example.org"
    signed_in = async_to_sync(aauthenticate)(username=typed, password=PASSWORD)
    assert signed_in.email == "jane@example.org"


@pytest.mark.parametrize(
    ("username", "password"),
    SIGNS_NOBODY_IN.values(),
    ids=SIGNS_NOBODY_IN,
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
    def test_the_address_in_capitals_signs_in(self, accounts, url, error):
        client = Client()

        response = client.post(
            url, {"username": "JANE@example.org", "password": PASSWORD}
        )

        assert response.status_code == 302
        assert client.session["_auth_user_id"]

    def test_a_name_that_is_not_an_address_shows_the_error_in_french_and_signs_nobody_in(
        self, accounts, url, error
    ):
        client = Client()

        response = client.post(url, {"username": "jane", "password": PASSWORD})

        assert response.status_code == 200
        assert "_auth_user_id" not in client.session
        message = response.context["form"].non_field_errors()[0]
        assert message == error
        assert "casse" not in message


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
