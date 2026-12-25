import re
from pathlib import Path

from django.utils import translation

from reststroke.pages.reasons import REASON_LABELS

PAGE = Path(__file__).parents[1] / "doc" / "reference" / "reason-codes.md"
SEPARATOR = re.compile(r"^\|(?:-+\|)+$")


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip("|").split("|")]


def _labelled_rows(text: str) -> dict[str, str]:
    """Return the label of each code, read in each table that has a column "Label".

    A table starts at a line that begins with "|", its first line is the header,
    and it ends at the first line that does not begin with "|". A row with more
    or fewer cells than its header fails, so a cell with a "|" is not read wrong.
    """
    rows = {}
    header = None
    for line in text.splitlines():
        if not line.startswith("|"):
            header = None
        elif header is None:
            header = _cells(line)
        elif "Label" in header and not SEPARATOR.match(line):
            row = dict(zip(header, _cells(line), strict=True))
            rows[row["Code"].strip("`")] = row["Label"]
    return rows


def test_the_reason_codes_page_lists_each_label_of_the_code_with_its_text():
    rows = _labelled_rows(PAGE.read_text())

    with translation.override("en"):
        labels = {code: str(label) for code, label in REASON_LABELS.items()}

    assert rows == labels
