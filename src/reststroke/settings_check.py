"""The check of the ``RESTSTROKE_*`` settings that a number, a flag, a list or a path bounds.

``ReststrokeConfig.ready()`` runs it at each start, WSGI and ASGI included, so
that a bad value stops the start with a message that names the setting, instead
of failing later in a request or in ``expire_calls``. A value changed at run
time (``override_settings``) is not checked again, except
that ``RESTSTROKE_REMINDER_SECONDS`` is checked at each reminder pass.
"""

from typing import TypeGuard

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils.module_loading import import_string

# Ten years. The code adds the seconds to a date, and a date ends at the year
# 9999; a fixed ceiling far from it is simple to check.
MAX_SECONDS = 10 * 365 * 24 * 60 * 60

SECONDS_SETTINGS = (
    "RESTSTROKE_DEADLINE_SECONDS",
    "RESTSTROKE_OUTCOME_SECONDS",
    "RESTSTROKE_REMINDER_SECONDS",
)


def _is_int(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def check_seconds(name: str, value: object) -> None:
    """Raise ``ImproperlyConfigured`` unless ``value`` is an int from 0 to ten years."""
    if not _is_int(value) or not 0 <= value <= MAX_SECONDS:
        raise ImproperlyConfigured(
            f"{name} must be an integer number of seconds from 0 to "
            f"{MAX_SECONDS}, not {value!r}."
        )


def check_settings() -> None:
    """Check each bounded ``RESTSTROKE_*`` setting that is set.

    Raises:
        ImproperlyConfigured: A number setting is not an int in its range, or
            ``RESTSTROKE_REFUSAL_SIGNAL`` is set to something else than
            ``True`` or ``False``, or a setting of the sign-in ways that may
            decide is not a path or a list of paths, names a backend that is not in
            ``AUTHENTICATION_BACKENDS``, or names a check that cannot be
            imported. An unset setting passes.
    """
    for name in SECONDS_SETTINGS:
        if hasattr(settings, name):
            check_seconds(name, getattr(settings, name))
    name = "RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT"
    if hasattr(settings, name):
        limit = getattr(settings, name)
        if not _is_int(limit) or limit < 0:
            raise ImproperlyConfigured(
                f"{name} must be an integer of 0 or more, not {limit!r}."
            )
    name = "RESTSTROKE_REFUSAL_SIGNAL"
    if hasattr(settings, name):
        flag = getattr(settings, name)
        if flag is not True and flag is not False:
            raise ImproperlyConfigured(f"{name} must be True or False, not {flag!r}.")
    _check_sign_in_ways()


def _check_sign_in_ways() -> None:
    """Check the two settings that name the sign-in ways that may decide."""
    name = "RESTSTROKE_DECIDING_BACKENDS"
    if hasattr(settings, name):
        backends = getattr(settings, name)
        if (
            not isinstance(backends, list | tuple | set | frozenset)
            or not backends
            or not all(isinstance(path, str) and path for path in backends)
        ):
            raise ImproperlyConfigured(
                f"{name} must be a list of dotted backend paths with at least one "
                f"path, not {backends!r}. An empty list would let nobody decide."
            )
        unknown = [
            path for path in backends if path not in settings.AUTHENTICATION_BACKENDS
        ]
        if unknown:
            raise ImproperlyConfigured(
                f"{name} names {unknown!r}, which is not in AUTHENTICATION_BACKENDS: "
                "no session could carry it, so nobody could decide."
            )
    name = "RESTSTROKE_DECIDING_CHECK"
    if hasattr(settings, name):
        path = getattr(settings, name)
        if not isinstance(path, str) or not path:
            raise ImproperlyConfigured(
                f"{name} must be the dotted path of a function, not {path!r}."
            )
        try:
            import_string(path)
        except ImportError as error:
            raise ImproperlyConfigured(
                f"{name} names {path!r}, which cannot be imported: {error}"
            ) from error
