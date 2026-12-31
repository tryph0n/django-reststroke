import re
from pathlib import Path

from django.utils import translation

from reststroke.calls.arrivals import COARSE_CODES, public_reason
from reststroke.calls.decisions import PERSON_REASONS, REFUSED_BY_PERSON
from reststroke.models import Tool
from reststroke.pages.reasons import REASON_LABELS
from reststroke.rights import (
    DECLARATION_CHANGED,
    NO_RIGHT_TO_DECIDE,
    TARGET_NOT_DECLARED,
    TARGET_NOT_FOUND,
    TARGET_NOT_VISIBLE,
)
from reststroke.rules.evaluation import (
    REFUSED_BY_RULE,
    SEVERAL_APPROVALS,
    TOOL_TO_REVIEW,
)
from reststroke.signals import refusal_codes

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


GATE_INTERFACE = PAGE.with_name("gate-interface.md")
CALL_CODE_TABLES = (
    "A rule decides or observes a call",
    "A person decides a call",
    "The arguments of the call",
    "The agent and the requester",
    "The rights and the target records",
)
PERSON_NAMED = "`not_allowed`, unless the list of the agent names "
WITH_TARGET = Tool(arguments={"id": {"type": "string", "target": True}})
WITHOUT_TARGET = Tool(arguments={"id": {"type": "string"}})
FORWARD_ONLY = {TOOL_TO_REVIEW, SEVERAL_APPROVALS}
KINDS_OF_ANSWER = (
    "The code",
    "One of the four codes of a person",
    "The code when the forward refuses the call; nothing while the call waits for a person",
)


def _agent_gets(text: str) -> dict[str, str]:
    """Return the cell "The agent gets" of each code of the tables of call codes."""
    rows = {}
    section = header = None
    for line in text.splitlines():
        if line.startswith("## "):
            section = line[3:]
        if not line.startswith("|"):
            header = None
        elif header is None:
            header = _cells(line)
        elif section in CALL_CODE_TABLES and not SEPARATOR.match(line):
            row = dict(zip(header, _cells(line), strict=True))
            rows[row["Code"].strip("`")] = row["The agent gets"]
    return rows


def _gate_interface_codes(text: str) -> dict[str, set[str]]:
    """Return the codes in backticks of each bullet of "The codes that the agent gets"."""
    start = text.index("## The codes that the agent gets")
    section = text[start : text.index("\n## ", start + 1)]
    bullets = {}
    for line in section.splitlines():
        match = re.match(r"- \*\*(.+?)\.\*\* (.*)", line)
        if match:
            bullets[match.group(1)] = set(
                re.findall(r"`([a-z_]+)`", match.group(2))
            ) - {"target"}
    return bullets


def _expected_cell(code: str) -> str | None:
    """Return the exact cell of a code that the agent gets in another form, else None."""
    if code in COARSE_CODES:
        who = (
            "each person who accepted the call"
            if code == NO_RIGHT_TO_DECIDE
            else "the requester"
        )
        return f"{PERSON_NAMED}{who}"
    if public_reason(code, WITH_TARGET) != code:
        if public_reason(code, WITHOUT_TARGET) == code:
            return "`target_not_visible` when the tool declares a `target` argument, else the code"
        return f"`{public_reason(code, WITH_TARGET)}`"
    return None


def test_the_agent_gets_column_gives_the_answer_of_the_code():
    rows = _agent_gets(PAGE.read_text())
    refusing = set(refusal_codes())

    assert rows
    assert refusing <= rows.keys()
    for code, cell in rows.items():
        expected = _expected_cell(code)
        if expected is not None:
            assert cell == expected, code
        elif code == REFUSED_BY_PERSON:
            assert cell == KINDS_OF_ANSWER[1], code
        elif code in PERSON_REASONS:
            assert cell == KINDS_OF_ANSWER[0], code
        elif code in FORWARD_ONLY:
            assert cell == KINDS_OF_ANSWER[2], code
        elif code in refusing:
            assert cell in (KINDS_OF_ANSWER[0], f"`{code}`"), code
        else:
            assert cell.startswith("Nothing"), code


def test_the_codes_that_the_agent_gets_are_the_lists_of_the_gate_interface():
    bullets = _gate_interface_codes(GATE_INTERFACE.read_text())
    refusing = set(refusal_codes())
    target_codes = {TARGET_NOT_VISIBLE, TARGET_NOT_FOUND, TARGET_NOT_DECLARED}
    person_codes = {REFUSED_BY_PERSON, REFUSED_BY_RULE}

    named = bullets["The codes about a person"] - {"not_allowed", "unknown_requester"}
    assert named == COARSE_CODES
    assert bullets["The target codes"] == target_codes | {DECLARATION_CHANGED}
    assert (
        bullets["The precise codes"]
        == refusing - COARSE_CODES - target_codes - person_codes
    )
