import gettext
from pathlib import Path

import reststroke


def test_french_texts_use_no_straight_apostrophe():
    mo = Path(reststroke.__file__).parent / "locale/fr/LC_MESSAGES/django.mo"
    with mo.open("rb") as catalog_file:
        catalog = gettext.GNUTranslations(catalog_file)._catalog

    # The key of a plural text is (msgid, index): only the values are French.
    straight = [text for text in catalog.values() if "'" in text]

    assert straight == []
