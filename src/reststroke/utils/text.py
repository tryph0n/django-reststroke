"""Texts that PostgreSQL cannot store, and their visible form.

PostgreSQL cannot store U+0000, and a surrogate code point (U+D800 to U+DFFF)
has no UTF-8 form. A text that holds one is refused when it is an argument, and
is stored with a visible mark in place of the character when it is another text.
"""

import re

# The mark of U+0000: the symbol for null.
NULL_MARK = "␀"
# The mark of a surrogate code point: the replacement character.
SURROGATE_MARK = "�"

_UNSTORABLE = re.compile(f"[{chr(0)}{chr(0xD800)}-{chr(0xDFFF)}]")


def has_unstorable(value: object) -> bool:
    """Return True when a text, or a text inside a mapping or a list, is unstorable.

    A key of a mapping counts as a text. Other values hold no text.
    """
    if isinstance(value, str):
        return _UNSTORABLE.search(value) is not None
    if isinstance(value, dict):
        return any(
            has_unstorable(key) or has_unstorable(item) for key, item in value.items()
        )
    if isinstance(value, list | tuple):
        return any(has_unstorable(item) for item in value)
    return False


def visible_text(text: str) -> str:
    """Return the text with a visible mark in place of each unstorable character."""
    return _UNSTORABLE.sub(
        lambda found: NULL_MARK if found.group() == "\x00" else SURROGATE_MARK, text
    )


def visible(value: object) -> object:
    """Return the value with a visible mark in place of each unstorable character.

    It goes inside mappings (keys too) and lists, and leaves other values as they are.
    """
    if isinstance(value, str):
        return visible_text(value)
    if isinstance(value, dict):
        return {visible_text(key): visible(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [visible(item) for item in value]
    return value
