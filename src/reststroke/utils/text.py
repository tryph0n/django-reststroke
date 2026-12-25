"""Texts that PostgreSQL cannot store, and their visible form.

PostgreSQL cannot store U+0000, and a surrogate code point (U+D800 to U+DFFF)
has no UTF-8 form. A text that holds one is refused when it is an argument, and
is stored with a visible mark in place of the character when it is another text.

The mark is U+2400 SYMBOL FOR NULL for U+0000 and U+FFFD REPLACEMENT CHARACTER
for a surrogate. The arrival marks the message, the justification and the
evidence of each call before it computes the fingerprint and saves the call. A
call refused for such an argument is stored with the marks in its arguments,
so the person who reads it sees where each character was.
"""

import re
from collections.abc import Iterator

# The mark of U+0000: the symbol for null.
NULL_MARK = "␀"
# The mark of a surrogate code point: the replacement character.
SURROGATE_MARK = "�"

_UNSTORABLE = re.compile(f"[{chr(0)}{chr(0xD800)}-{chr(0xDFFF)}]")


def iter_texts(value: object) -> Iterator[str]:
    """Yield each text of a value: the value itself, or each string and key inside it.

    A key of a mapping counts as a text. Other values hold no text. The parts
    come from a stack, the part added last first, so the order is fixed, and a
    deep nesting cannot exhaust the recursion limit.

    Args:
        value: A text, a mapping, a list, a tuple, or any other value.

    Yields:
        Each text of the value.
    """
    stack = [value]
    while stack:
        current = stack.pop()
        if isinstance(current, str):
            yield current
        elif isinstance(current, dict):
            for key, item in current.items():
                stack.extend((key, item))
        elif isinstance(current, list | tuple):
            stack.extend(current)


def has_unstorable(value: object) -> bool:
    """Return True when a text, or a text inside a mapping or a list, is unstorable."""
    return any(_UNSTORABLE.search(text) is not None for text in iter_texts(value))


def visible_text(text: str) -> str:
    """Return the text with a visible mark in place of each unstorable character."""
    return _UNSTORABLE.sub(
        lambda found: NULL_MARK if found.group() == "\x00" else SURROGATE_MARK, text
    )


def _visible_keys(source: dict) -> dict[object, str]:
    """Map each key of the mapping to its marked form, with no two the same.

    A key with no unstorable character keeps its name. A marked key that would
    equal another key is given a suffix `` (2)``, `` (3)``, and so on, so that no
    value is lost.
    """
    taken = {key for key in source if isinstance(key, str) and not _is_marked(key)}
    renamed = {}
    for key in source:
        if not isinstance(key, str) or not _is_marked(key):
            renamed[key] = key
            continue
        marked = visible_text(key)
        candidate, number = marked, 1
        while candidate in taken:
            number += 1
            candidate = f"{marked} ({number})"
        taken.add(candidate)
        renamed[key] = candidate
    return renamed


def _is_marked(text: str) -> bool:
    return _UNSTORABLE.search(text) is not None


def visible(value: object) -> object:
    """Return the value with a visible mark in place of each unstorable character.

    It goes inside mappings (keys too) and lists, and leaves other values as they
    are. When two keys of a mapping become the same after the marks, the later
    marked one gets a suffix `` (2)``, so each value stays. The walk uses a stack.
    """
    if isinstance(value, str):
        return visible_text(value)
    if not isinstance(value, dict | list | tuple):
        return value
    root = {} if isinstance(value, dict) else []
    stack = [(value, root)]
    while stack:
        source, target = stack.pop()
        if isinstance(source, dict):
            keys = _visible_keys(source)
            pairs = [(keys[key], item) for key, item in source.items()]
        else:
            pairs = [(None, item) for item in source]
        for key, item in pairs:
            if isinstance(item, dict | list | tuple):
                copy = {} if isinstance(item, dict) else []
                stack.append((item, copy))
            else:
                copy = visible_text(item) if isinstance(item, str) else item
            if isinstance(target, dict):
                target[key] = copy
            else:
                target.append(copy)
    return root
