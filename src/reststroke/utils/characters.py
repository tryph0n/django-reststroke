"""The characters that a text argument can refuse or that a reader cannot see.

``kind_of()`` gives the kind of a character that a text argument can refuse:
control, format or bidi. ``is_hidden()`` tells whether a reader cannot see a
character as itself, and ``show_hidden()`` shows each such character as a
visible escape, so the review page of a tool shows its whole definition.

The format ranges of ``kind_of()`` are fixed: they are the Unicode ``Cf``
characters and the ``Default_Ignorable_Code_Point`` code points of Unicode 18.0,
so the answer does not follow the Unicode version of the host's Python. A code
point that Unicode reserves for future format characters (U+2065, U+FFF0 to
U+FFF8, U+E0000 to U+E0FFF) is in the list, assigned or not. Any other
unassigned code point is not. ``is_hidden()`` also reads the category of the
character in the Unicode version of the host's Python, and flags U+2800 BRAILLE
PATTERN BLANK, a symbol that shows as a blank (``_BLANK_SYMBOLS``). ``kind_of()``
does not flag it, so a text argument that holds it is still accepted.
"""

import re
import unicodedata
from bisect import bisect_right

CONTROL = "control"
FORMAT = "format"
BIDI = "bidi"

# The Unicode Bidi_Control set: they can make a reader see another order of text.
_BIDI = frozenset(
    chr(code)
    for code in (0x061C, 0x200E, 0x200F, *range(0x202A, 0x202F), *range(0x2066, 0x206A))
)
# Category Cc, and line separator and paragraph separator (category Zl and Zp),
# which show as line breaks.
_CONTROL_RANGES = ((0x0000, 0x001F), (0x007F, 0x009F), (0x2028, 0x2029))
# Cf and Default_Ignorable_Code_Point of Unicode 18.0, sorted and not overlapping.
_FORMAT_RANGES = (
    (0x00AD, 0x00AD),
    (0x034F, 0x034F),
    (0x0600, 0x0605),
    (0x061C, 0x061C),
    (0x06DD, 0x06DD),
    (0x070F, 0x070F),
    (0x0890, 0x0891),
    (0x08E2, 0x08E2),
    (0x115F, 0x1160),
    (0x17B4, 0x17B5),
    (0x180B, 0x180F),
    (0x200B, 0x200F),
    (0x202A, 0x202E),
    (0x2060, 0x206F),
    (0x3164, 0x3164),
    (0xFE00, 0xFE0F),
    (0xFEFF, 0xFEFF),
    (0xFFA0, 0xFFA0),
    (0xFFF0, 0xFFFB),
    (0x110BD, 0x110BD),
    (0x110CD, 0x110CD),
    (0x13430, 0x1343F),
    (0x1BCA0, 0x1BCA3),
    (0x1D173, 0x1D17A),
    (0xE0000, 0xE0FFF),
)
# Characters of a category that is not a space, that show as a blank: the Unicode
# NamesList says of U+2800 BRAILLE PATTERN BLANK (category So) that it "is imaged
# as a fixed-width blank in many fonts" and "does not act as a space". Only
# ``is_hidden()`` reads this set.
_BLANK_SYMBOLS = frozenset(chr(code) for code in (0x2800,))


def _in(ranges: tuple[tuple[int, int], ...], code: int) -> bool:
    index = bisect_right(ranges, (code, 0x10FFFF)) - 1
    return index >= 0 and ranges[index][0] <= code <= ranges[index][1]


def kind_of(character: str) -> str | None:
    """Return ``control``, ``format`` or ``bidi`` for a refusable character, else None."""
    if character in _BIDI:
        return BIDI
    code = ord(character)
    if _in(_CONTROL_RANGES, code):
        return CONTROL
    if _in(_FORMAT_RANGES, code):
        return FORMAT
    return None


def is_hidden(character: str) -> bool:
    """Return whether a reader cannot see the character as itself.

    True for a refusable character (``kind_of``), and for the categories that
    show as nothing or as another character: private use, surrogate,
    unassigned, any space other than the ASCII space, and U+2800 BRAILLE
    PATTERN BLANK, which shows as a blank.
    """
    if kind_of(character) is not None or character in _BLANK_SYMBOLS:
        return True
    category = unicodedata.category(character)
    return category in ("Co", "Cs", "Cn") or (category == "Zs" and character != " ")


# What ``show_hidden`` writes for one character, to find it again in a shown text.
SHOWN_ESCAPE = re.compile(r"\\u[0-9a-f]{4}|\\U[0-9a-f]{8}")


def show_hidden(text: str) -> str:
    """Return ``text`` with each hidden character as a visible escape.

    The escape is a backslash and ``uXXXX``, or ``UXXXXXXXX`` above U+FFFF.
    Other characters, accented letters included, stay as they are.
    """
    return "".join(
        (f"\\u{ord(c):04x}" if ord(c) <= 0xFFFF else f"\\U{ord(c):08x}")
        if is_hidden(c)
        else c
        for c in text
    )


def show_lines(text: str) -> list[str]:
    """Return the lines of ``text``, each with its hidden characters shown.

    The text is split at the line feed only, so a line feed is a line break and
    is not escaped; any other control character, a carriage return included,
    is escaped by ``show_hidden``.

    Args:
        text: The text to split and show.

    Returns:
        One string for each line, with no line feed in it.
    """
    return [show_hidden(line) for line in text.split("\n")]


def show_text(text: str) -> str:
    """Return ``text`` with each hidden character as a visible escape.

    A line feed stays a line feed, so a page can show it as a line break
    (``show_lines()``).
    """
    return "\n".join(show_lines(text))
