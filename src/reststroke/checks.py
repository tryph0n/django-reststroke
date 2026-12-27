"""System checks that report an installation reststroke does not support.

``ReststrokeConfig.ready()`` registers them, so ``manage.py check`` and the
commands that run the checks (``runserver``, ``migrate``) show them. A default
database that is not PostgreSQL is an error, which stops those commands;
``USE_TZ = False`` is a warning.
"""

from typing import Any

from django.conf import settings
from django.core.checks import CheckMessage, Error, Warning
from django.db import connections


def check_installation(**kwargs: Any) -> list[CheckMessage]:
    """Report a default database that is not PostgreSQL and ``USE_TZ = False``.

    Args:
        **kwargs: The arguments that Django passes to a check (``app_configs``,
            ``databases``); not used.

    Returns:
        The error or warnings, empty for a supported installation.
    """
    messages: list[CheckMessage] = []
    vendor = connections["default"].vendor
    if vendor != "postgresql":
        messages.append(
            Error(
                f"The default database is {vendor}, not PostgreSQL.",
                hint=(
                    "reststroke needs PostgreSQL. Set DATABASES['default'] to a "
                    "PostgreSQL database."
                ),
                id="reststroke.E001",
            )
        )
    if not settings.USE_TZ:
        messages.append(
            Warning(
                "USE_TZ is False.",
                hint=(
                    "reststroke needs timezone-aware datetimes: with naive ones "
                    "the arrival of a call raises ValueError, the gate gets an "
                    "HTTP 500 and the agent gets no_answer. Set USE_TZ = True."
                ),
                id="reststroke.W002",
            )
        )
    return messages
