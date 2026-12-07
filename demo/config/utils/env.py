"""Readers for environment variables, used by the demo settings.

Each helper reads one variable and converts it to a Python type. The caller
passes the variable name. ``config/settings.py`` names most of the variables
the demo reads, but not all: the tool server (``demo_tools``) runs outside
Django and reads its own variables, and ``demo_tools_account`` reads the
password of its database account.
"""

import os

from django.core.exceptions import ImproperlyConfigured


def env_bool(name: str) -> bool:
    """Read a true/false environment variable. Absent or empty means false."""
    value = os.environ.get(name, "").strip().lower()
    if value in {"true", "1"}:
        return True
    if value in {"false", "0", ""}:
        return False
    raise ImproperlyConfigured(
        f"{name} must be 'true', 'false', '1' or '0', not {value!r}."
    )


def env_list(name: str) -> list[str]:
    """Read a comma-separated environment variable.

    Items are stripped and empty items dropped, so stray spaces or commas are
    harmless. Absent or empty means an empty list.
    """
    return [
        item.strip() for item in os.environ.get(name, "").split(",") if item.strip()
    ]
