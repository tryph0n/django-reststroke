"""Read the compiled French catalog of the demo."""

import gettext
from pathlib import Path

MO = Path(__file__).resolve().parents[1] / "locale/fr/LC_MESSAGES/django.mo"


def compiled_catalog() -> dict[str, str]:
    """Gives ``{msgid: msgstr}`` of ``django.mo``, without its header.

    Python has no public call that lists the texts of a ``.mo`` file:
    ``_catalog`` is the dict that ``GNUTranslations`` reads.
    """
    with MO.open("rb") as file:
        catalog = gettext.GNUTranslations(file)._catalog
    return {text: french for text, french in catalog.items() if text}
