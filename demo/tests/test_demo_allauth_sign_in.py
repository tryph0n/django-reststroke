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

import pytest
from config.utils.env import env_bool
from demo_users import person, superuser
from django.contrib.auth import get_user_model
from django.contrib.auth import views as auth_views
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.test import Client, override_settings
from django.urls import (
    NoReverseMatch,
    URLPattern,
    URLResolver,
    get_resolver,
    resolve,
    reverse,
)
from test_demo_sign_in import CSP_BLOCKED

pytestmark = pytest.mark.django_db

PASSWORD = "a-long-password-7"
DEMO_DIR = Path(__file__).resolve().parents[1]
ALLAUTH_ON = override_settings(
    ROOT_URLCONF="urls_allauth",
    LOGIN_URL="account_login",
    LOGOUT_REDIRECT_URL="account_login",
)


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


def import_settings(env_value):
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
    person("alice@acme.example", password=PASSWORD)

    response = sign_in(Client(), "Alice@Acme.example")

    assert response.status_code == 302
    assert response.url == reverse("reststroke_inbox:list")


def test_an_empty_sign_in_gives_the_focus_to_the_error_of_the_first_field_only():
    html = sign_in(Client(), "", "").content.decode()

    focused = re.findall(r"<[^>]*\bautofocus\b[^>]*>", html)
    first = re.search(r'<span class="reststroke-error"[^>]*>', html).group()
    assert focused == [first]


@pytest.mark.parametrize(
    ("email", "password"),
    [
        ("alice@acme.example", "wrong"),
        ("nobody@acme.example", PASSWORD),
    ],
    ids=["wrong password", "unknown address"],
)
def test_a_wrong_password_or_an_unknown_address_signs_nobody_in(email, password):
    person("alice@acme.example", password=PASSWORD)
    client = Client()

    response = sign_in(client, email, password)

    assert response.status_code == 200
    assert "_auth_user_id" not in client.session


def test_the_next_page_is_kept_by_the_sign_in():
    person("alice@acme.example", password=PASSWORD)
    target = reverse("reststroke_inbox:follow_up_view", args=["mine"])

    response = sign_in(Client(), "alice@acme.example", next=target)

    assert response.url == target


def test_a_person_who_is_not_signed_in_and_opens_the_admin_goes_to_the_sign_in():
    response = Client().get(reverse("admin:index"))

    assert response.status_code == 302
    admin_login = response.url
    follow = Client().get(admin_login)
    assert follow.status_code == 302
    assert follow.url.startswith(reverse("account_login"))


def test_a_password_posted_to_the_admin_login_changes_no_session():
    person("alice@acme.example", password=PASSWORD)
    superuser("root@acme.example", password=PASSWORD)
    client = Client()
    sign_in(client, "root@acme.example")

    response = client.post(
        reverse("admin:login"),
        {"username": "alice@acme.example", "password": PASSWORD},
    )

    assert response.status_code == 405
    alice = get_user_model().objects.get(email="alice@acme.example")
    root = get_user_model().objects.get(email="root@acme.example")
    assert client.session["_auth_user_id"] == str(root.pk) != str(alice.pk)


def test_the_admin_login_signs_nobody_in_when_nobody_is_signed_in():
    person("root@acme.example", password=PASSWORD, is_staff=True)
    client = Client()

    response = client.post(
        reverse("admin:login"),
        {"username": "root@acme.example", "password": PASSWORD},
    )

    assert response.status_code == 302
    assert response.url.startswith(reverse("account_login"))
    assert "_auth_user_id" not in client.session


def test_the_sign_in_route_is_the_view_of_django_allauth():
    assert resolve("/accounts/login/").func.__module__.startswith("allauth.")


def test_sign_out_ends_the_session_and_goes_to_the_sign_in_page():
    person("alice@acme.example", password=PASSWORD)
    client = Client()
    sign_in(client, "alice@acme.example")
    inbox = client.get(reverse("reststroke_inbox:follow_up_view", args=["mine"]))
    assert re.search(r'action="/accounts/logout/"', inbox.content.decode())

    response = client.post(reverse("logout"))

    assert response.status_code == 302
    assert response.url == reverse("account_login")
    assert (
        client.get(
            reverse("reststroke_inbox:follow_up_view", args=["mine"])
        ).status_code
        == 302
    )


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
    assert "Mot de passe" in html
    assert [
        n for n, p in CSP_BLOCKED.items() if re.search(p, html, re.IGNORECASE)
    ] == []


@pytest.mark.parametrize("value", [None, "", "false", "0", "FALSE"])
def test_the_setting_is_off_when_unset_or_false(value):
    result = import_settings(value)

    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["False", "login"]


@pytest.mark.parametrize("value", ["true", "1", "True"])
def test_the_setting_is_on_and_points_the_login_to_django_allauth(value):
    result = import_settings(value)

    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["True", "account_login"]


def test_a_wrong_value_stops_the_start_with_an_error_that_names_the_variable():
    result = import_settings("yes")

    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr
    assert "DEMO_ALLAUTH_SIGN_IN must be" in result.stderr


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, False),
        ("", False),
        ("false", False),
        ("0", False),
        ("FALSE", False),
        ("true", True),
        ("1", True),
        (" True ", True),
    ],
)
def test_env_bool_reads_true_false_and_absent(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("DEMO_FLAG", raising=False)
    else:
        monkeypatch.setenv("DEMO_FLAG", value)

    assert env_bool("DEMO_FLAG") is expected


def test_env_bool_refuses_another_value_and_names_the_variable(monkeypatch):
    monkeypatch.setenv("DEMO_FLAG", "yes")

    with pytest.raises(ImproperlyConfigured, match="DEMO_FLAG must be"):
        env_bool("DEMO_FLAG")


def view_classes(patterns):
    for pattern in patterns:
        if isinstance(pattern, URLResolver):
            yield from view_classes(pattern.url_patterns)
        elif isinstance(pattern, URLPattern):
            yield getattr(pattern.callback, "view_class", None)


def test_no_route_of_the_demo_is_a_django_login_view():
    classes = [c for c in view_classes(get_resolver().url_patterns) if c]

    assert not [c for c in classes if issubclass(c, auth_views.LoginView)]


@pytest.mark.parametrize(
    "path",
    [
        "/accounts/email/",
        "/accounts/password/change/",
        "/accounts/password/reset/",
        "/accounts/2fa/",
        "/accounts/2fa/totp/activate/",
        "/accounts/2fa/totp/deactivate/",
        "/accounts/2fa/trust/",
        "/accounts/2fa/reauthenticate/",
    ],
)
def test_the_pages_of_django_allauth_that_change_an_address_a_password_or_a_factor_do_not_exist(
    path,
):
    person("alice@acme.example", password=PASSWORD)
    client = Client()
    sign_in(client, "alice@acme.example")

    assert client.get(path).status_code == 404
    assert client.post(path, {}).status_code == 404
