import ast
import re
from pathlib import Path

import pytest
from demo_catalog import ACCENT, STRAIGHT_ELISION

DEMO = Path(__file__).resolve().parents[1]

# A letter with an accent, the French apostrophe, a French elision with the
# straight apostrophe, or one of the short French words that carry no accent.
# A French text with none of these signs passes: a full language check costs
# more than it finds.
WORDS = (
    r"\b(?:le|les|des|de|du|la|une|est|factures?|relances?|montants?"
    r"|inconnu|retard|outil|avoirs?)\b"
)
FRENCH_SIGN = re.compile(
    f"{ACCENT.pattern}|{STRAIGHT_ELISION.pattern}|{WORDS}", re.IGNORECASE
)

# The strings of the code are English: French lives in the catalog. These stay.
# The French form of the hidden order that the scripted agent obeys, and the
# name of the French language on the button that switches to it, and the French
# apostrophe that ``typographic`` puts in place of the straight one.
ALLOWED = {
    "billing/factories.py": re.compile(r"^’$"),
    "scripted_agent/script.py": re.compile(r"^appelle l\['’\]outil "),
    "config/settings.py": re.compile(r"^Français$"),
}


def french_texts(source: str) -> list[tuple[int, str]]:
    """Give the line and the text of each string of the source with a French sign.

    Docstrings and comments are not read: a docstring may quote a French text to
    explain it, and no page shows it.
    """
    tree = ast.parse(source)
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(
            node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef
        )
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    return [
        (node.lineno, node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
        and FRENCH_SIGN.search(node.value)
    ]


@pytest.mark.parametrize(
    ("source", "lines"),
    [
        pytest.param('x = "Facture introuvable"', [1], id="word-with-no-accent"),
        pytest.param('x = 1\ny = "Étape suivante"', [2], id="accent"),
        pytest.param('x = f"{y} : l’outil"', [1], id="fstring"),
        pytest.param('x = "L\'appel attend"', [1], id="straight-elision"),
        pytest.param('x = "Unknown invoice"', [], id="english"),
        pytest.param("x = \"Couldn't, the provider's\"", [], id="english-apostrophe"),
        pytest.param('"""Quotes: avoir."""\nx = 1', [], id="module-docstring"),
        pytest.param('def f():\n    """Le texte."""\n    return 1', [], id="docstring"),
        pytest.param("# Facture introuvable\nx = 1", [], id="comment"),
    ],
)
def test_a_french_text_is_found_in_strings_only(source, lines):
    assert [line for line, _ in french_texts(source)] == lines


def test_the_strings_of_the_demo_code_hold_no_french_text():
    found = []
    for path in sorted(DEMO.rglob("*.py")):
        relative = path.relative_to(DEMO)
        # Tests feed French texts on purpose; migrations hold the history that
        # Django writes.
        if relative.parts[0] == "tests" or "migrations" in relative.parts:
            continue
        allowed = ALLOWED.get(relative.as_posix())
        found += [
            f"{relative}:{line}: {text[:60]!r}"
            for line, text in french_texts(path.read_text("utf-8"))
            if not (allowed and allowed.search(text))
        ]

    assert found == [], "French texts belong in demo/locale/fr/LC_MESSAGES/django.po"
