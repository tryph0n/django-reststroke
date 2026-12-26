import gettext
import re
from pathlib import Path

import reststroke

# An ordinary space before one of these signs, or after the opening quote.
ORDINARY_SPACE = re.compile(r" [:;!?»]|« ")


def test_french_texts_use_no_ordinary_space_at_the_signs_of_a_pair():
    mo = Path(reststroke.__file__).parent / "locale/fr/LC_MESSAGES/django.mo"
    with mo.open("rb") as catalog_file:
        catalog = gettext.GNUTranslations(catalog_file)._catalog

    # The header holds the plural forms, written as a program, not French text.
    breaks = [
        text
        for key, text in catalog.items()
        if key != "" and ORDINARY_SPACE.search(text)
    ]

    assert breaks == []
