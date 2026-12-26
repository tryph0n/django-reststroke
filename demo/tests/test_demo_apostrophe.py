import io
import re
import tokenize
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[1]

# A French elision with the straight apostrophe: l'adresse, qu'une, jusqu'à.
STRAIGHT_ELISION = re.compile(
    r"(?<![\w])(?:[cdjlmnst]|qu|jusqu|lorsqu|puisqu)'(?=[^\W\d_])", re.IGNORECASE
)


def straight_elisions(source: str) -> list[int]:
    """Gives the line of each string of the source that holds a straight elision."""
    tokens = tokenize.generate_tokens(io.StringIO(source).readline)
    lines = []
    for token in tokens:
        if token.type != tokenize.STRING:
            continue
        for match in STRAIGHT_ELISION.finditer(token.string):
            lines.append(token.start[0] + token.string.count("\n", 0, match.start()))
    return lines


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param('x = "L\'appel à la porte"', [1], id="french-elision"),
        pytest.param('x = "le programme s\'arrête"\n', [1], id="elision-after-word"),
        pytest.param('"""Two\nlines : l\'outil"""', [2], id="docstring-line"),
        pytest.param('x = "l’outil l[\'’]outil"', [], id="typographic"),
        pytest.param("x = \"Couldn't, the provider's\"", [], id="english"),
        pytest.param("x = \"WHERE state = 'open'\"", [], id="sql-literal"),
        pytest.param("# l'appel dans un commentaire\nx = 1", [], id="comment"),
    ],
)
def test_straight_elision_is_found_in_strings_only(source, expected):
    assert straight_elisions(source) == expected


def test_french_texts_of_the_demo_use_no_straight_apostrophe():
    found = []
    for path in sorted(DEMO.rglob("*.py")):
        relative = path.relative_to(DEMO)
        if relative.parts[0] == "tests":
            continue
        found += [
            f"{relative}:{line}" for line in straight_elisions(path.read_text("utf-8"))
        ]

    assert found == []
