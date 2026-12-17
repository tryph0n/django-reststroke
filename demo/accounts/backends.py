from typing import Any

from asgiref.sync import sync_to_async
from django.contrib.auth.backends import ModelBackend
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.views.decorators.debug import sensitive_variables

from accounts.models import User


def _is_address(value: Any) -> bool:
    if not isinstance(value, str) or not value:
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
    address, or that matches two accounts, signs nobody in. When no account is
    found, the password hasher runs once, as in ``ModelBackend``, so that the
    time does not tell an unknown address from a wrong password (the helpers of
    Django 6.1 for this are not in Django 5.2).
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
        if user is None:
            User().set_password(password)
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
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
        if user is None:
            await sync_to_async(User().set_password, thread_sensitive=False)(password)
            return None
        if await user.acheck_password(password) and self.user_can_authenticate(user):
            return user
        return None
