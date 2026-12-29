"""The language of the demo, for the code with Django and the code without it.

One variable, ``DEMO_LANGUAGE``, holds ``fr`` or ``en``; absent or empty means
French. This module is the only place that reads it and that gives the error
for an unknown value. The settings (``config/settings.py``) call
``language()`` and the three programs without Django (the tool server, the
scripted agent and the LangGraph agent) call ``language_or_exit()`` first
thing, so each stops at the start, not at the first text.

Texts are English in the code and French in the catalog of the demo
(``locale/fr/LC_MESSAGES/django.mo``). ``gettext()`` reads that same catalog with
the ``gettext`` module of the standard library, so a program without Django
translates like the web app does and imports no Django. In the web app, use the
Django functions: they follow the active language.
"""

import gettext as _gettext
import os
from functools import lru_cache
from pathlib import Path

VARIABLE = "DEMO_LANGUAGE"
LANGUAGES = ("fr", "en")
DEFAULT = "fr"
LOCALE_DIR = Path(__file__).resolve().parent / "locale"
DOMAIN = "django"


class UnknownLanguage(ValueError):
    """The variable holds a value that is neither ``fr`` nor ``en``."""


def language() -> str:
    """Return the language of the start: ``fr`` or ``en``.

    Raises:
        UnknownLanguage: the variable holds another value. A silent French
            would hide a typing error.
    """
    value = os.environ.get(VARIABLE, "").strip().lower()
    if not value:
        return DEFAULT
    if value not in LANGUAGES:
        raise UnknownLanguage(
            f"{VARIABLE} must be 'fr' or 'en' (or absent or empty for 'fr'), "
            f"not {value!r}."
        )
    return value


def language_or_exit() -> str:
    """Return the language, or stop the program with the error of ``language()``."""
    try:
        return language()
    except UnknownLanguage as error:
        raise SystemExit(str(error)) from None


@lru_cache
def _translations(code: str) -> _gettext.NullTranslations:
    if code == "en":
        return _gettext.NullTranslations()
    return _gettext.translation(DOMAIN, str(LOCALE_DIR), [code])


def gettext(text: str) -> str:
    """Return ``text`` (English) in the language of the start.

    For code that runs without Django. The catalog tool finds the text from this
    call, as it does for the Django functions.
    """
    return _translations(language()).gettext(text)


def pgettext(context: str, text: str) -> str:
    """Return ``text`` (English) of a ``context`` in the language of the start.

    Same as ``gettext()``, for a text with a context. The data that the seed
    stores use the context ``"stored text"``, the log lines the context
    ``"log line"`` and the answers of the tools the context ``"tool answer"``.
    The check of the typography of the catalog reads these three contexts (their
    French texts keep ordinary spaces).
    """
    return _translations(language()).pgettext(context, text)
