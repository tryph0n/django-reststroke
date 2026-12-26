import re
from pathlib import Path

import pytest
from demo_strings import string_parts

NOTIFICATIONS = Path(__file__).resolve().parents[1] / "billing/notifications.py"

# An ordinary space before one of these signs, or after the opening quote.
ORDINARY_SPACE = re.compile(r" [:;!?»]|« ")


def breaks_of(source: str) -> list[int]:
    """Gives the line of each string of the source with an ordinary space at a sign."""
    return [
        start + text.count("\n", 0, match.start())
        for start, text in string_parts(source)
        for match in ORDINARY_SPACE.finditer(text)
    ]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param('x = "Page de décision : "', [1], id="colon"),
        pytest.param('x = f"Rappel : {y}"', [1], id="fstring"),
        pytest.param('x = "a\\n« b »"', [1, 1], id="guillemets"),
        pytest.param('x = "Page de décision\\u00a0: "', [], id="no-break-space"),
        pytest.param("# Page : un commentaire\nx = 1", [], id="comment"),
    ],
)
def test_an_ordinary_space_at_a_sign_is_found_in_strings_only(source, expected):
    assert breaks_of(source) == expected


def test_the_emails_of_the_demo_use_no_ordinary_space_at_these_signs():
    found = [
        f"{NOTIFICATIONS.name}:{line}"
        for line in breaks_of(NOTIFICATIONS.read_text("utf-8"))
    ]

    assert found == []
