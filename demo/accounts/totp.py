"""The TOTP second factor of a demo account.

django-allauth makes a TOTP factor in code with ``TOTP.activate``, in an internal
module. The seed and the command ``add_totp_factor`` both give a factor through
``give_totp_factor``, so that a change of that module touches one place.
"""

from urllib.parse import quote, urlencode

from allauth.mfa.models import Authenticator
from allauth.mfa.totp.internal.auth import TOTP
from django.conf import settings
from django.db import transaction

from accounts.models import User


class AlreadyHasFactor(Exception):
    """The account already has a TOTP factor: django-allauth keeps one."""


def has_totp_factor(user: User) -> bool:
    return Authenticator.objects.filter(
        user=user, type=Authenticator.Type.TOTP
    ).exists()


@transaction.atomic
def give_totp_factor(user: User, secret: str) -> None:
    """Give ``user`` a TOTP factor with ``secret`` (base32).

    Raises:
        AlreadyHasFactor: the account has a TOTP factor; nothing changes.
    """
    if has_totp_factor(user):
        raise AlreadyHasFactor(user.email)
    TOTP.activate(user, secret)


def totp_uri(user: User, secret: str) -> str:
    """Return the ``otpauth://`` address that an authenticator app reads."""
    params = {"secret": secret, "issuer": settings.MFA_TOTP_ISSUER}
    return f"otpauth://totp/{quote(user.email)}?{urlencode(params, quote_via=quote)}"
