"""Read the French catalog of the demo and the texts that its code marks."""

import ast
from pathlib import Path

DEMO = Path(__file__).resolve().parents[1]
PO = DEMO / "locale/fr/LC_MESSAGES/django.po"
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


def po_entries(text: str) -> dict[str, tuple[str, bool]]:
    """Gives ``{msgid: (msgstr, fuzzy)}`` of a ``.po`` text, without its header."""
    entries = {}
    for block in text.split("\n\n"):
        fields = {"msgid": "", "msgstr": ""}
        current = None
        fuzzy = False
        for line in block.splitlines():
            if line.startswith("#,"):
                fuzzy = "fuzzy" in line
            elif line.startswith(("msgid ", "msgstr ")):
                current, quoted = line.split(" ", 1)
                fields[current] = ast.literal_eval(quoted)
            elif line.startswith('"') and current:
                fields[current] += ast.literal_eval(line)
        if fields["msgid"]:
            entries[fields["msgid"]] = (fields["msgstr"], fuzzy)
    return entries


def problems(marked: set[str], entries: dict[str, tuple[str, bool]]) -> list[str]:
    """Say what is wrong in the catalog: a text with no entry, an entry that no
    code marks, an empty French text and a fuzzy one."""
    found = [f"not in the catalog: {text!r}" for text in sorted(marked - set(entries))]
    found += [f"no longer marked: {text!r}" for text in sorted(set(entries) - marked)]
    for text, (french, fuzzy) in sorted(entries.items()):
        if not french:
            found.append(f"no French text: {text!r}")
        if fuzzy:
            found.append(f"fuzzy: {text!r}")
    return found
