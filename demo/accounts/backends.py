from typing import Any

from django.contrib.auth import (
    acheck_password_with_timing_attack_mitigation,
    check_password_with_timing_attack_mitigation,
)
from django.contrib.auth.backends import ModelBackend
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.views.decorators.debug import sensitive_variables

from accounts.models import User

EMAIL_MAX_LENGTH = 254


def _is_address(value: Any) -> bool:
    if not isinstance(value, str) or not 0 < len(value) <= EMAIL_MAX_LENGTH:
        return False
    try:
        validate_email(value)
    except ValidationError:
        return False
    return True


def _only(users: list[User]) -> User | None:
    """Return the account if there is exactly one, else nobody."""
    return users[0] if len(users) == 1 else None


class EmailBackend(ModelBackend):
    """Sign in by the address, typed in any case.

    It takes the place of ``ModelBackend``, which would still accept a value
    that is not an address. The permissions, ``get_user()`` and the refusal of
    an inactive account are those of ``ModelBackend``. A value that is not an
    address, or that matches two accounts, signs nobody in.
    """

    @sensitive_variables("password")
    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get(User.USERNAME_FIELD)
        if username is None or password is None:
            return None
        user = None
        if _is_address(username):
            matches = User._default_manager.filter(email__iexact=username)[:2]
            user = _only(list(matches))
        if check_password_with_timing_attack_mitigation(
            user, password
        ) and self.user_can_authenticate(user):
            return user
        return None

    @sensitive_variables("password")
    async def aauthenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get(User.USERNAME_FIELD)
        if username is None or password is None:
            return None
        user = None
        if _is_address(username):
            matches = User._default_manager.filter(email__iexact=username)[:2]
            user = _only([found async for found in matches])
        if await acheck_password_with_timing_attack_mitigation(
            user, password
        ) and self.user_can_authenticate(user):
            return user
        return None
