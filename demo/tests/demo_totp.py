"""Helpers of the tests of the TOTP second factor of the demo accounts.

The sign-in tests set the URL configuration of django-allauth with
``override_settings``, as ``test_demo_allauth_sign_in.py``.
"""

import base64
import hashlib
import hmac
import struct
import time
from io import StringIO
from urllib.parse import parse_qs, urlsplit

import pytest
from billing.demo_data import PASSWORD
from django.core.cache import cache
from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse
from test_demo_allauth_sign_in import ALLAUTH_ON


@pytest.fixture
def sign_in_on():
    # A code is used once: django-allauth remembers the used codes in the cache.
    cache.clear()
    # Not DEMO_ALLAUTH_SIGN_IN: ``config.urls`` reads it when it is first
    # imported, so only ``seed`` sets it, around the command.
    with ALLAUTH_ON, override_settings(MFA_TOTP_TOLERANCE=1):
        yield


def code_of(secret):
    """Return the current code of a base32 secret (RFC 6238: SHA-1, 30 s, 6 digits)."""
    counter = struct.pack(">Q", int(time.time()) // 30)
    digest = hmac.new(base64.b32decode(secret), counter, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{number % 10**6:06d}"


def seed(**settings_override):
    out = StringIO()
    with override_settings(**settings_override):
        call_command("seed_demo", stdout=out)
    return out.getvalue()


def secret_in(uri):
    return parse_qs(urlsplit(uri).query)["secret"][0]


def password_step(client, email, password=PASSWORD):
    return client.post(reverse("account_login"), {"login": email, "password": password})


def code_step(client, code):
    return client.post(reverse("mfa_authenticate"), {"code": code})
