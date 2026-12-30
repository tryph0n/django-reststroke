"""Read the compiled French catalog of the demo, and the texts of the seeded rows."""

import gettext
import re
from pathlib import Path

from billing.models import Customer, Invoice
from django.contrib.auth import get_user_model

from reststroke.models import Agent, Call, Decision, KindOfWork, Tool

# A letter with an accent, or the French apostrophe: a sign of a French text.
ACCENT = re.compile(r"[à-öø-ÿœ’]", re.IGNORECASE)

# A French elision with the straight apostrophe: l'adresse, qu'une, jusqu'à.
STRAIGHT_ELISION = re.compile(
    r"(?<![\w])(?:[cdjlmnst]|qu|jusqu|lorsqu|puisqu)'(?=[^\W\d_])", re.IGNORECASE
)

# An ordinary space before one of these signs, or after the opening quote.
ORDINARY_SPACE = re.compile(r" [:;!?»]|« ")

STORED_TEXT = "stored text\x04"

MO = Path(__file__).resolve().parents[1] / "locale/fr/LC_MESSAGES/django.mo"


def compiled_catalog() -> dict[str, str]:
    """Gives ``{msgid: msgstr}`` of ``django.mo``, without its header.

    Python has no public call that lists the texts of a ``.mo`` file:
    ``_catalog`` is the dict that ``GNUTranslations`` reads.
    """
    with MO.open("rb") as file:
        catalog = gettext.GNUTranslations(file)._catalog
    return {text: french for text, french in catalog.items() if text}


def texts_of_the_data():
    """Give each text that a person reads in the rows of the seed."""
    users = get_user_model().objects.all()
    arguments = [
        value
        for call in Call.objects.all()
        for value in (call.arguments or {}).values()
        if isinstance(value, str)
    ]
    definitions = [tool.definition for tool in Tool.objects.all()]
    return [
        *(text for user in users for text in (user.first_name, user.last_name)),
        *Customer.objects.values_list("name", flat=True),
        *Invoice.objects.values_list("notes", flat=True),
        *Agent.objects.values_list("purpose", flat=True),
        *(
            text
            for kind in KindOfWork.objects.all()
            for text in (kind.name, kind.what_to_check)
        ),
        *Tool.objects.values_list("what_to_check", flat=True),
        *Tool.objects.values_list("what_it_does", flat=True),
        *(
            text
            for call in Call.objects.all()
            for text in (call.requester_message, call.justification)
        ),
        *Decision.objects.values_list("reason", flat=True),
        *arguments,
        *(d.get(key) or "" for d in definitions for key in ("title", "description")),
    ]


def french_texts_of_the_data():
    """Give each French text of the rows of the seed and of the calls since."""
    stored = [
        french
        for key, french in compiled_catalog().items()
        if key.startswith(STORED_TEXT)
    ]
    texts = [text for text in texts_of_the_data() if text]
    assert texts
    return [t for t in texts if ACCENT.search(t) or any(f in t for f in stored)]
