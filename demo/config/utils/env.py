"""Parsers for environment variables, used by the demo settings.

They only convert a value. ``config/settings.py`` stays the one place that
names the variables the demo reads, so ``.env.example`` can be checked
against a single file.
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
