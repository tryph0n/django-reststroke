"""The demo with every sign-in through django-allauth (DEMO_ALLAUTH_SIGN_IN).

Django reads the installed apps once, so the apps of django-allauth are loaded
in every run; the setting changes the URLs and LOGIN_URL, and these tests set
the same values with ``override_settings``.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

import django
import pytest
from demo_users import person, superuser
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, override_settings
from django.urls import NoReverseMatch, resolve, reverse

pytestmark = pytest.mark.django_db

PASSWORD = "a-long-password-7"
DEMO_DIR = Path(__file__).resolve().parents[1]
ALLAUTH_ON = override_settings(
    ROOT_URLCONF="urls_allauth",
    LOGIN_URL="account_login",
    LOGOUT_REDIRECT_URL="account_login",
)
CSP_BLOCKED = {
    "style element": r"<style\b",
    "style attribute": r"\sstyle\s*=",
    "script element": r"<script\b",
    "event handler attribute": r"\son[a-z]+\s*=",
}


@pytest.fixture(autouse=True)
def _allauth_on():
    # The sign-in of django-allauth limits failed attempts with the cache.
    cache.clear()
    with ALLAUTH_ON:
        yield


def sign_in(client, email, password=PASSWORD, **extra):
    return client.post(
        reverse("account_login"), {"login": email, "password": password, **extra}
    )


def settings_error(env_value):
    """Import the settings with the variable set to ``env_value``; None unsets it."""
    env = {
        key: value for key, value in os.environ.items() if key != "DEMO_ALLAUTH_SIGN_IN"
    }
    env["DJANGO_DEBUG"] = "true"
    if env_value is not None:
        env["DEMO_ALLAUTH_SIGN_IN"] = env_value
    return subprocess.run(
        [
            sys.executable,
            "-c",
            "import config.settings as s; print(s.DEMO_ALLAUTH_SIGN_IN, s.LOGIN_URL)",
        ],
        cwd=DEMO_DIR,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_an_account_with_no_factor_signs_in_with_its_address_and_password():
    person("alice@entreprise.example", password=PASSWORD)

    response = sign_in(Client(), "Alice@Entreprise.example")

    assert response.status_code == 302
    assert response.url == reverse("reststroke_inbox:list")


@pytest.mark.parametrize(
    ("email", "password"),
    [
        ("alice@entreprise.example", "wrong"),
        ("nobody@entreprise.example", PASSWORD),
    ],
    ids=["wrong password", "unknown address"],
)
def test_a_wrong_password_or_an_unknown_address_signs_nobody_in(email, password):
    person("alice@entreprise.example", password=PASSWORD)
    client = Client()

    response = sign_in(client, email, password)

    assert response.status_code == 200
    assert "_auth_user_id" not in client.session


def test_the_next_page_is_kept_by_the_sign_in():
    person("alice@entreprise.example", password=PASSWORD)
    target = reverse("reststroke_inbox:mine")

    response = sign_in(Client(), "alice@entreprise.example", next=target)

    assert response.url == target


def test_a_person_who_is_not_signed_in_and_opens_the_admin_goes_to_the_sign_in():
    response = Client().get(reverse("admin:index"))

    assert response.status_code == 302
    admin_login = response.url
    follow = Client().get(admin_login)
    assert follow.status_code == 302
    assert follow.url.startswith(reverse("account_login"))


def test_a_password_posted_to_the_admin_login_changes_no_session():
    person("alice@entreprise.example", password=PASSWORD)
    superuser("root@entreprise.example", password=PASSWORD)
    client = Client()
    sign_in(client, "root@entreprise.example")

    response = client.post(
        reverse("admin:login"),
        {"username": "alice@entreprise.example", "password": PASSWORD},
    )

    assert response.status_code == 405
    alice = get_user_model().objects.get(email="alice@entreprise.example")
    root = get_user_model().objects.get(email="root@entreprise.example")
    assert client.session["_auth_user_id"] == str(root.pk) != str(alice.pk)


def test_the_admin_login_signs_nobody_in_when_nobody_is_signed_in():
    person("root@entreprise.example", password=PASSWORD, is_staff=True)
    client = Client()

    response = client.post(
        reverse("admin:login"),
        {"username": "root@entreprise.example", "password": PASSWORD},
    )

    assert response.status_code == 302
    assert response.url.startswith(reverse("account_login"))
    assert "_auth_user_id" not in client.session


def test_the_sign_in_route_is_the_view_of_django_allauth():
    assert resolve("/accounts/login/").func.__module__.startswith("allauth.")


def test_sign_out_ends_the_session_and_goes_to_the_sign_in_page():
    person("alice@entreprise.example", password=PASSWORD)
    client = Client()
    sign_in(client, "alice@entreprise.example")
    inbox = client.get(reverse("reststroke_inbox:mine"))
    assert re.search(r'action="/accounts/logout/"', inbox.content.decode())

    response = client.post(reverse("logout"))

    assert response.status_code == 302
    assert response.url == reverse("account_login")
    assert client.get(reverse("reststroke_inbox:mine")).status_code == 302


def test_the_demo_offers_no_page_to_create_an_account():
    page = Client().get(reverse("account_login"))

    assert reverse("account_login") == "/accounts/login/"
    assert "signup" not in page.content.decode().lower()
    with pytest.raises(NoReverseMatch):
        reverse("account_signup")
    assert Client().get("/accounts/signup/").status_code == 404


def test_the_sign_in_page_is_in_french_and_holds_no_inline_style_or_script():
    html = Client().get(reverse("account_login")).content.decode()

    assert "Connexion" in html
    assert "Sign In" not in html
    assert "Mot de passe" in html
    assert [
        n for n, p in CSP_BLOCKED.items() if re.search(p, html, re.IGNORECASE)
    ] == []


@pytest.mark.skipif(
    django.VERSION < (6, 0), reason="Django 5.2 has no CSP middleware (added in 6.0)"
)
def test_the_sign_in_page_sends_the_csp_header():
    assert "Content-Security-Policy" in Client().get(reverse("account_login"))


@pytest.mark.parametrize("value", [None, "", "false", "0", "FALSE"])
def test_the_setting_is_off_when_unset_or_false(value):
    result = settings_error(value)

    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["False", "login"]


@pytest.mark.parametrize("value", ["true", "1", "True"])
def test_the_setting_is_on_and_points_the_login_to_django_allauth(value):
    result = settings_error(value)

    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["True", "account_login"]


def test_a_wrong_value_stops_the_start_with_an_error_that_names_the_variable():
    result = settings_error("yes")

    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr
    assert "DEMO_ALLAUTH_SIGN_IN must be" in result.stderr
