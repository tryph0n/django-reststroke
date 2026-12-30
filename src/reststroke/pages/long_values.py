"""Which values of a call the page shows as long, and the words about their size.

The agent chooses each value, so no value may hide the end of another or push
the decision away without a word. A value is long when, as the page shows it
(each hidden character already an escape), it has 12 lines or more, or more
than 480 characters. A long value shows its size and says where it ends; the
decision comes after the last value (see the page of a call).
"""

from django.utils.translation import gettext

LONG_LINES = 12
LONG_CHARACTERS = 480
# A main argument longer than this keeps its place but not the large type.
LARGE_MAIN_CHARACTERS = 120


def line_count(text: str) -> int:
    """Return the number of lines of a shown text."""
    return text.count("\n") + 1


def is_long(text: str) -> bool:
    """Return whether a shown text is a long value."""
    return line_count(text) >= LONG_LINES or len(text) > LONG_CHARACTERS


def size_text(text: str) -> str:
    """Return the size of a long value, as the page tells it, or "" for a short one.

    Args:
        text: The value, as the page shows it.
    """
    if not is_long(text):
        return ""
    lines = line_count(text)
    if lines >= LONG_LINES:
        return gettext("%(n)d lines, all shown") % {"n": lines}
    return gettext("%(n)d characters, all shown") % {"n": len(text)}


def reminder_text(text: str) -> str:
    """Return the text for the reminder before the decision.

    A short text stays as it is. A long text becomes its size and a pointer to
    where to read it.

    Args:
        text: The value, as the page shows it.
    """
    if not is_long(text):
        return text
    lines = line_count(text)
    if lines >= LONG_LINES:
        return gettext("%(n)d lines: read them above") % {"n": lines}
    return gettext("%(n)d characters: read them above") % {"n": len(text)}
