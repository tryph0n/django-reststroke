import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
PAGE = ROOT / "doc" / "explanation" / "guarantees-map.md"
PROOF = re.compile(
    r"\[`(?P<name>test_\w+)`\]"
    r"\(https://github\.com/tryph0n/django-reststroke/blob/main/(?P<path>tests/[\w/]+\.py)\)"
)


def _proofs(text: str) -> list[tuple[str, str]]:
    """Return the (test name, file path) of the column "Proof" of each table row."""
    proofs = []
    for line in text.splitlines():
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if (
            line.startswith("|")
            and len(cells) == 4
            and (found := PROOF.fullmatch(cells[1]))
        ):
            proofs.append((found["name"], found["path"]))
    return proofs


def test_each_test_named_in_the_guarantees_table_is_defined_in_the_file_that_its_link_opens():
    proofs = _proofs(PAGE.read_text())

    assert len(proofs) == 12
    for name, path in proofs:
        source = (ROOT / path).read_text()
        assert re.search(rf"^(?:async )?def {name}\(", source, re.MULTILINE), (
            name,
            path,
        )
