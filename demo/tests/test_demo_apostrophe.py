import re
from pathlib import Path

import pytest
from demo_strings import string_parts

DEMO = Path(__file__).resolve().parents[1]

# A French elision with the straight apostrophe: l'adresse, qu'une, jusqu'à.
STRAIGHT_ELISION = re.compile(
    r"(?<![\w])(?:[cdjlmnst]|qu|jusqu|lorsqu|puisqu)'(?=[^\W\d_])", re.IGNORECASE
)


def straight_elisions(source: str) -> list[int]:
    """Gives the line of each string of the source that holds a straight elision."""
    return [
        start + text.count("\n", 0, match.start())
        for start, text in string_parts(source)
        for match in STRAIGHT_ELISION.finditer(text)
    ]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param('x = "L\'appel à la porte"', [1], id="french-elision"),
        pytest.param('x = "le programme s\'arrête"\n', [1], id="elision-after-word"),
        pytest.param('"""Two\nlines : l\'outil"""', [2], id="docstring-line"),
        pytest.param('x = f"Adresse pour l\'application : {y}"\n', [1], id="fstring"),
        pytest.param('x = f"""a\n{y} l\'outil"""', [2], id="fstring-line"),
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
        # Tests feed inputs as a person types them; migrations hold history
        # that no page shows and that Django writes.
        if relative.parts[0] == "tests" or "migrations" in relative.parts:
            continue
        found += [
            f"{relative}:{line}" for line in straight_elisions(path.read_text("utf-8"))
        ]

    assert found == []
