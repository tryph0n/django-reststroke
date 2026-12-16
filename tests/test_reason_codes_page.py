import re
from pathlib import Path

from django.utils import translation

from reststroke.pages.reasons import REASON_LABELS

PAGE = Path(__file__).parents[1] / "doc" / "reference" / "reason-codes.md"
ROW = re.compile(r"^\| `([a-z_]+)` \| (.+?) \| `[A-Z_]+` \|$")


def test_the_reason_codes_page_lists_each_label_of_the_code_with_its_text():
    rows = {}
    for line in PAGE.read_text().splitlines():
        match = ROW.match(line)
        if match:
            rows[match.group(1)] = match.group(2)

    with translation.override("en"):
        labels = {code: str(label) for code, label in REASON_LABELS.items()}

    assert rows == labels
