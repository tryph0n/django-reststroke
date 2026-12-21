"""System checks that report an installation reststroke does not support.

``ReststrokeConfig.ready()`` registers them, so ``manage.py check`` and the
commands that run the checks (``runserver``, ``migrate``) show them. They are
warnings, not errors: a project can still start, and a test project may run on
another database on purpose.
"""

from typing import Any

from django.conf import settings
from django.core.checks import CheckMessage, Warning
from django.db import connections


def check_installation(**kwargs: Any) -> list[CheckMessage]:
    """Report a default database that is not PostgreSQL and ``USE_TZ = False``.

    Args:
        **kwargs: The arguments that Django passes to a check (``app_configs``,
            ``databases``); not used.

    Returns:
        The warnings, empty for a supported installation.
    """
    messages: list[CheckMessage] = []
    vendor = connections["default"].vendor
    if vendor != "postgresql":
        messages.append(
            Warning(
                f"The default database is {vendor}, not PostgreSQL.",
                hint=(
                    "reststroke supports only PostgreSQL: on other databases "
                    "select_for_update() may have no effect, so the locks that "
                    "keep a call from being decided twice do not hold. Set "
                    "DATABASES['default'] to a PostgreSQL database."
                ),
                id="reststroke.W001",
            )
        )
    if not settings.USE_TZ:
        messages.append(
            Warning(
                "USE_TZ is False.",
                hint=(
                    "reststroke needs timezone-aware datetimes: with naive ones "
                    "the arrival of a call raises ValueError and the agent gets "
                    "an HTTP 500. Set USE_TZ = True."
                ),
                id="reststroke.W002",
            )
        )
    return messages
