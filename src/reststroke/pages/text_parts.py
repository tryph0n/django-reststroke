"""A sentence cut into the words and the values that it quotes.

A page shows a value apart from the words around it (in code type), because a
text from outside can hold any word. A translated sentence holds each value as
a named placeholder, ``%(name)s``, so a language can move it.
"""

import re
from collections.abc import Mapping
from typing import NamedTuple

PLACEHOLDER = re.compile(r"%\((\w+)\)s")


class Part(NamedTuple):
    """One piece of a sentence.

    Attributes:
        text: The text, its hidden characters already shown as escapes.
        is_value: True for a value or a name that the page marks apart from the
            words.
        url: The address that the text links to, or "" for no link.
    """

    text: str
    is_value: bool = False
    url: str = ""


def parts_of(sentence: str, values: Mapping[str, str | list[Part]]) -> list[Part]:
    """Return the parts of a translated sentence, each placeholder filled.

    Args:
        sentence: The sentence, with ``%(name)s`` for each value.
        values: For each name, the text of a value, or the parts of a list of
            values already built.

    Returns:
        The words and the values in the order of the sentence, with no empty
        word.
    """
    parts: list[Part] = []
    for index, piece in enumerate(PLACEHOLDER.split(sentence)):
        if index % 2 == 0:
            if piece:
                parts.append(Part(piece))
            continue
        value = values[piece]
        parts.extend([Part(value, True)] if isinstance(value, str) else value)
    return parts


def text_of(parts: list[Part]) -> str:
    """Return the parts as one plain text, for a place that holds no markup."""
    return "".join(part.text for part in parts)
