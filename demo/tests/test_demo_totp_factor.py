"""The command that gives a TOTP factor to an account, and the pages around it."""

import re
from io import StringIO

import pytest
from allauth.mfa.models import Authenticator
from billing.demo_data import PASSWORD
from demo_totp import code_of, code_step, password_step, secret_in, sign_in_on  # noqa: F401
from demo_users import person, superuser
from django.core.management import CommandError, call_command
from django.test import Client
from django.urls import reverse
from test_demo_sign_in import CSP_BLOCKED

pytestmark = pytest.mark.django_db


@pytest.mark.usefixtures("sign_in_on")
def test_the_step_gives_an_account_of_createsuperuser_its_factor():
    superuser("root@entreprise.example", password=PASSWORD)
    out = StringIO()

    call_command("add_totp_factor", "Root@Entreprise.example", stdout=out)

    uri = re.search(r"otpauth://\S+", out.getvalue()).group(0)
    client = Client()
    first = password_step(client, "root@entreprise.example")
    assert first.url == reverse("mfa_authenticate")
    assert "_auth_user_id" not in client.session
    assert code_step(client, code_of(secret_in(uri))).status_code == 302
    assert "_auth_user_id" in client.session


def test_the_step_refuses_an_address_with_no_account_and_changes_nothing():
    with pytest.raises(CommandError, match="nobody@entreprise.example"):
        call_command("add_totp_factor", "nobody@entreprise.example")

    assert not Authenticator.objects.exists()


def test_the_step_refuses_an_account_that_has_a_factor_and_keeps_that_factor():
    person("root@entreprise.example", password=PASSWORD)
    call_command("add_totp_factor", "root@entreprise.example", stdout=StringIO())
    before = list(Authenticator.objects.values())

    with pytest.raises(CommandError, match="root@entreprise.example"):
        call_command("add_totp_factor", "root@entreprise.example")

    assert list(Authenticator.objects.values()) == before


@pytest.mark.usefixtures("sign_in_on")
def test_the_code_page_is_in_french_and_holds_no_inline_style_or_script():
    person("alice@entreprise.example", password=PASSWORD)
    call_command("add_totp_factor", "alice@entreprise.example", stdout=StringIO())
    client = Client()
    password_step(client, "alice@entreprise.example")

    html = client.get(reverse("mfa_authenticate")).content.decode()

    assert "Authentification à deux facteurs" in html
    assert [
        n for n, p in CSP_BLOCKED.items() if re.search(p, html, re.IGNORECASE)
    ] == []


def test_the_admin_shows_no_page_of_the_authenticators():
    client = Client()
    client.force_login(superuser("root@entreprise.example", password=PASSWORD))

    assert client.get("/admin/mfa/authenticator/").status_code == 404
