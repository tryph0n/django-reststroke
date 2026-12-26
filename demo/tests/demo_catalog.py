"""Read the French catalog of the demo and the texts that its code marks."""

import ast
import gettext
from pathlib import Path

DEMO = Path(__file__).resolve().parents[1]
MO = DEMO / "locale/fr/LC_MESSAGES/django.mo"
MARKS = {"_", "gettext", "gettext_lazy"}


def marked_texts() -> set[str]:
    """Gives the text of each call of ``_``, ``gettext`` and ``gettext_lazy``.

    Tests and migrations are left out: a migration holds the texts of the models
    as Django wrote them. The texts of the templates come from the catalogs of
    Django and django-allauth, so the demo marks none in a template.
    """
    texts = set()
    for path in DEMO.rglob("*.py"):
        parts = path.relative_to(DEMO).parts
        if parts[0] == "tests" or "migrations" in parts:
            continue
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in MARKS
                and isinstance(node.args[0], ast.Constant)
            ):
                texts.add(node.args[0].value)
    return texts


def compiled_catalog() -> dict[str, str]:
    """Gives ``{msgid: msgstr}`` of ``django.mo``, without its header.

    ``msgfmt`` leaves out an entry with no French text and a fuzzy one, so
    neither is in the result. Python has no public call that lists the texts of
    a ``.mo`` file: ``_catalog`` is the dict that ``GNUTranslations`` reads.
    """
    with MO.open("rb") as file:
        catalog = gettext.GNUTranslations(file)._catalog
    return {text: french for text, french in catalog.items() if text}


def problems(marked: set[str], catalog: dict[str, str]) -> list[str]:
    """Say what is wrong in the catalog: a marked text that it lacks (no entry,
    no French text, or a fuzzy entry), and an entry that no code marks."""
    found = [f"not in the catalog: {text!r}" for text in sorted(marked - set(catalog))]
    found += [f"no longer marked: {text!r}" for text in sorted(set(catalog) - marked)]
    return found
