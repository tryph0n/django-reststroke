"""The language of the demo for Django code that no request starts."""

from collections.abc import Callable
from functools import wraps
from typing import Any

from django.conf import settings
from django.utils import translation


def in_demo_language(function: Callable[..., None]) -> Callable[..., None]:
    """Run the function with the language of the start, not the one of the screen.

    For what a person at another screen does not read: an email, and the output
    of a command (which has no request, so the active language is a default).
    """

    @wraps(function)
    def wrapper(*args: Any, **kwargs: Any) -> None:
        with translation.override(settings.DEMO_LANGUAGE):
            function(*args, **kwargs)

    return wrapper
