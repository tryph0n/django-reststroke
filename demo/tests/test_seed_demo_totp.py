"""seed_demo gives each demo user a TOTP factor when the sign-in setting is on."""

import re

import pytest
from allauth.mfa.models import Authenticator
from billing.demo_data import PASSWORD, USERS
from demo_totp import code_of, code_step, password_step, secret_in, seed, sign_in_on  # noqa: F401
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

pytestmark = pytest.mark.django_db

TOTP = Authenticator.Type.TOTP


def uris_of(output):
    return dict(re.findall(r"^(\S+@\S+) : (otpauth://\S+)$", output, re.MULTILINE))


@pytest.mark.usefixtures("sign_in_on")
def test_with_the_setting_on_a_demo_user_needs_the_code_of_a_factor_set_up_after_the_first_seed():
    uris = uris_of(seed(DEMO_ALLAUTH_SIGN_IN=True))
    seed(DEMO_ALLAUTH_SIGN_IN=True)

    assert set(uris) == set(USERS)
    for user in get_user_model().objects.filter(email__in=USERS):
        assert Authenticator.objects.filter(user=user, type=TOTP).count() == 1
    assert not Authenticator.objects.exclude(user__email__in=USERS).exists()
    email = "alice@entreprise.example"
    user = get_user_model().objects.get(email=email)
    client = Client()
    first = password_step(client, email)
    assert first.status_code == 302
    assert first.url == reverse("mfa_authenticate")
    assert "_auth_user_id" not in client.session

    wrong = code_step(client, "000000")
    assert wrong.status_code == 200
    assert "_auth_user_id" not in client.session

    done = code_step(client, code_of(secret_in(uris[email])))
    assert done.status_code == 302
    assert done.url == reverse("reststroke_inbox:list")
    assert client.session["_auth_user_id"] == str(user.pk)


def test_with_the_setting_off_the_seed_gives_no_factor_and_removes_none():
    seed(DEMO_ALLAUTH_SIGN_IN=False)
    assert not Authenticator.objects.exists()
    seed(DEMO_ALLAUTH_SIGN_IN=True)
    seed(DEMO_ALLAUTH_SIGN_IN=False)

    assert Authenticator.objects.count() == len(USERS)
    client = Client()
    response = client.post(
        reverse("login"), {"username": "alice@entreprise.example", "password": PASSWORD}
    )
    assert response.status_code == 302
    assert response.url == reverse("reststroke_inbox:list")
    assert "_auth_user_id" in client.session
