"""No tracked text file cites a number of the tracker, except the changelog."""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
SKIPPED = {"CHANGELOG.md"}
BINARY_PROBE = 8000

TRACKER_NUMBER = re.compile(
    r"(?<![&\w/#])#\d{1,4}(?![\w-])"
    r"|\bT\d+(?:\.\d+)+[a-z]?\b"
    r"|\b(?:[Ii]ssues?|PRs?|[Pp]ull requests?|[Tt]ickets?)\s+\d{1,4}\b"
    r"|github\.com/tryph0n/django-reststroke/(?:issues|pull)/\d+"
    r"|django-reststroke#\d+"
)


def tracker_numbers(text):
    """Return each cite of a number of the tracker in a line of text."""
    return [match.group(0) for match in TRACKER_NUMBER.finditer(text)]


def tracked_text_files():
    """Yield each tracked file that is text and not the changelog."""
    listing = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True
    ).stdout
    for name in listing.decode().split("\0"):
        path = ROOT / name
        if not name or name in SKIPPED or not path.is_file():
            continue
        data = path.read_bytes()
        if b"\0" in data[:BINARY_PROBE]:
            continue
        yield name, data.decode(errors="replace")


HASH = "#" + "12"
REPO = "github.com/tryph0n/django-reststroke"


@pytest.mark.parametrize(
    "sample",
    [
        pytest.param(f"the rule ({HASH})", id="hash-number"),
        pytest.param("see T" + "2.1 here", id="ticket-id"),
        pytest.param("in issue " + "12", id="word-issue-number"),
        pytest.param("the PR " + "12", id="word-pr-number"),
        pytest.param("the pull request " + "12", id="word-pull-request-number"),
        pytest.param("the ticket " + "12", id="word-ticket-number"),
        pytest.param(f"https://{REPO}/issues/" + "12", id="issue-link"),
        pytest.param(f"https://{REPO}/pull/" + "12", id="pull-link"),
        pytest.param("tryph0n/django-reststroke" + HASH, id="short-form"),
    ],
)
def test_the_check_flags_each_kind_of_number(sample):
    assert tracker_numbers(sample)


@pytest.mark.parametrize(
    "sample",
    [
        pytest.param("fill: #" + "000000;", id="colour-of-six-digits"),
        pytest.param("[a](#2-read-the-call)", id="markdown-anchor"),
        pytest.param("blob/main/f.py#L28-L39", id="github-line-anchor"),
        pytest.param("a &#" + "169; sign", id="html-entity"),
        pytest.param("Closes #N", id="placeholder"),
        pytest.param("the issue tracker and the pull request form", id="words-only"),
        pytest.param(f"https://{REPO}/commit/c18bf1e", id="commit-link"),
    ],
)
def test_the_check_leaves_each_other_kind_alone(sample):
    assert tracker_numbers(sample) == []


def test_no_tracked_text_file_cites_a_number_of_the_tracker():
    found = []
    scanned = 0
    for name, text in tracked_text_files():
        scanned += 1
        for number, line in enumerate(text.splitlines(), start=1):
            found.extend(f"{name}:{number}: {m}" for m in tracker_numbers(line))
    assert scanned > 0, "the scan read no file"
    assert found == []
