import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
PAGE = ROOT / "doc" / "explanation" / "guarantees-map.md"
PROOF = re.compile(
    r"\[`(?P<name>test_\w+)`\]"
    r"\(https://github\.com/tryph0n/django-reststroke/blob/main/(?P<path>tests/[\w/]+\.py)\)"
)


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip("|").split("|")]


def _proof_cells(text: str) -> list[str]:
    """Return the cell "Proof" of each data row of the table that has this column.

    A row with more or fewer cells than the header fails, so a cell with a "|"
    is not read wrong.
    """
    cells = []
    header = None
    for line in text.splitlines():
        if not line.startswith("|"):
            header = None
        elif header is None:
            header = _cells(line) if "Proof" in line else []
        elif header and not set(line) <= set("|-"):
            cells.append(dict(zip(header, _cells(line), strict=True))["Proof"])
    return cells


def test_each_test_named_in_the_guarantees_table_is_defined_in_the_file_that_its_link_opens():
    cells = _proof_cells(PAGE.read_text())

    assert cells
    for cell in cells:
        proofs = cell.split("; ")
        for proof in proofs:
            found = PROOF.fullmatch(proof)
            assert found, cell
            source = (ROOT / found["path"]).read_text()
            pattern = rf"^(?:async )?def {found['name']}\("
            assert re.search(pattern, source, re.MULTILINE), cell
