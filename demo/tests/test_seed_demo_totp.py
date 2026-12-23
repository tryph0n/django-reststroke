"""seed_demo gives each demo user a TOTP factor when the sign-in setting is on."""

import re

import pytest
from allauth.mfa.models import Authenticator
from billing.demo_data import PASSWORD, TOTP_SECRETS, USERS
from demo_totp import code_of, code_step, password_step, secret_in, seed, sign_in_on  # noqa: F401
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

pytestmark = pytest.mark.django_db

TOTP = Authenticator.Type.TOTP


def uris_of(output):
    return dict(re.findall(r"^(\S+@\S+) : (otpauth://\S+)$", output, re.MULTILINE))


@pytest.mark.usefixtures("sign_in_on")
def test_with_the_setting_on_each_demo_user_needs_the_code_of_the_seeded_factor():
    seed(DEMO_ALLAUTH_SIGN_IN=True)
    output = seed(DEMO_ALLAUTH_SIGN_IN=True)
    uris = uris_of(output)

    assert set(uris) == set(USERS)
    for email, uri in uris.items():
        user = get_user_model().objects.get(email=email)
        assert Authenticator.objects.filter(user=user, type=TOTP).count() == 1

        client = Client()
        first = password_step(client, email)
        assert first.status_code == 302
        assert first.url == reverse("mfa_authenticate")
        assert "_auth_user_id" not in client.session

        wrong = code_step(client, "000000")
        assert wrong.status_code == 200
        assert "_auth_user_id" not in client.session

        done = code_step(client, code_of(secret_in(uri)))
        assert done.status_code == 302
        assert done.url == reverse("reststroke_inbox:list")
        assert client.session["_auth_user_id"] == str(user.pk)


@pytest.mark.usefixtures("sign_in_on")
def test_a_second_seed_keeps_the_key_of_an_authenticator_app_set_up_after_the_first():
    first = uris_of(seed(DEMO_ALLAUTH_SIGN_IN=True))
    second = uris_of(seed(DEMO_ALLAUTH_SIGN_IN=True))

    assert first == second
    assert {e: secret_in(u) for e, u in second.items()} == TOTP_SECRETS


@pytest.mark.parametrize("seed_again", [False, True])
def test_with_the_setting_off_the_seed_gives_no_factor_and_the_sign_in_asks_for_none(
    seed_again,
):
    seed(DEMO_ALLAUTH_SIGN_IN=False)
    assert not Authenticator.objects.exists()
    seed(DEMO_ALLAUTH_SIGN_IN=True)
    assert Authenticator.objects.filter(type=TOTP).count() == len(USERS)
    if seed_again:
        seed(DEMO_ALLAUTH_SIGN_IN=False)

    client = Client()
    response = client.post(
        reverse("login"), {"username": "alice@entreprise.example", "password": PASSWORD}
    )

    assert response.status_code == 302
    assert response.url == reverse("reststroke_inbox:list")
    assert "_auth_user_id" in client.session
