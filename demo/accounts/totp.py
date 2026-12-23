"""The TOTP second factor of a demo account.

Everything that the demo needs from the internals of django-allauth is here:
``TOTP.activate`` and ``generate_totp_secret`` come from an internal module of
``allauth.mfa``. The seed and the command ``add_totp_factor`` use only the
functions of this module, so that a change of that module touches one place.
"""

from allauth.mfa.adapter import get_adapter as get_mfa_adapter
from allauth.mfa.models import Authenticator
from allauth.mfa.totp.internal.auth import TOTP, generate_totp_secret
from django.db import transaction

from accounts.models import User


class AlreadyHasFactor(Exception):
    """The account already has a TOTP factor: django-allauth keeps one."""


def _totp_factors(user: User):
    return Authenticator.objects.filter(user=user, type=Authenticator.Type.TOTP)


def new_totp_secret() -> str:
    """Return a random base32 secret."""
    return generate_totp_secret()


@transaction.atomic
def give_totp_factor(user: User, secret: str) -> None:
    """Give ``user`` a TOTP factor with ``secret`` (base32).

    Raises:
        AlreadyHasFactor: the account has a TOTP factor; nothing changes.
    """
    if _totp_factors(user).exists():
        raise AlreadyHasFactor(user.email)
    TOTP.activate(user, secret)


@transaction.atomic
def replace_totp_factor(user: User, secret: str) -> None:
    """Give ``user`` a TOTP factor with ``secret``, in place of any other."""
    _totp_factors(user).delete()
    TOTP.activate(user, secret)


def totp_uri(user: User, secret: str) -> str:
    """Return the ``otpauth://`` address that an authenticator app reads."""
    return get_mfa_adapter().build_totp_url(user, secret)
