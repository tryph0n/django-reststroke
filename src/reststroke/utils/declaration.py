"""The declared arguments of a tool, and the check of a call against them.

``Tool.arguments`` maps each argument name to ``{"type": ..., "required": ...}``.
``type`` is one of ``string``, ``integer``, ``number``, ``boolean``, ``object``
and ``array``, or ``any`` for a value of free shape. ``required`` (true by
default) refuses a call that leaves the argument out. A call must name only
declared arguments, so an empty declaration is a tool with no argument.

A ``string`` argument can also declare ``max_length`` (a number of characters;
no limit when absent), ``allow_control`` and ``allow_format`` (both false by
default). A text with a control character (Unicode category ``Cc``, the line
break included) is refused unless ``allow_control`` is true; a text with a format
character (``Cf``, the bidirectional controls included, such as U+202E) is
refused unless ``allow_format`` is true. U+0000 and surrogate code points are
refused in every text of a call, whatever the declaration says.
"""

import unicodedata
from collections.abc import Mapping

from reststroke.utils.text import has_unstorable

# A required argument is absent from the call.
MISSING_ARGUMENT = "missing_argument"
# The call names an argument that the tool does not declare.
UNEXPECTED_ARGUMENT = "unexpected_argument"
# The value of an argument is not of its declared type.
WRONG_TYPE = "wrong_type"
# The declaration is broken: not a mapping, an entry that is not a mapping, or
# a type that is not one of the types above.
UNKNOWN_TYPE = "unknown_type"
# A text of the call holds U+0000 or a surrogate code point, which PostgreSQL
# cannot store: an argument name, or a text inside an argument, whatever its type.
UNSTORABLE_CHARACTER = "unstorable_character"
# A string argument is longer than the declared ``max_length``.
TEXT_TOO_LONG = "text_too_long"
# A string argument holds a control or format character that the tool does not allow.
CHARACTER_NOT_ALLOWED = "character_not_allowed"


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


_CHECKS = {
    "any": lambda value: True,
    "string": lambda value: isinstance(value, str),
    "integer": lambda value: isinstance(value, int) and not isinstance(value, bool),
    "number": _is_number,
    "boolean": lambda value: isinstance(value, bool),
    "object": lambda value: isinstance(value, dict),
    "array": lambda value: isinstance(value, list),
}


def _check_text(declared: Mapping[str, object], text: str) -> str | None:
    max_length = declared.get("max_length")
    if max_length is not None:
        if (
            not isinstance(max_length, int)
            or isinstance(max_length, bool)
            or max_length < 0
        ):
            return UNKNOWN_TYPE
        if len(text) > max_length:
            return TEXT_TOO_LONG
    allowed = set()
    if declared.get("allow_control", False):
        allowed.add("Cc")
    if declared.get("allow_format", False):
        allowed.add("Cf")
    for character in text:
        category = unicodedata.category(character)
        if category in ("Cc", "Cf") and category not in allowed:
            return CHARACTER_NOT_ALLOWED
    return None


def check_arguments(
    declaration: Mapping[str, Mapping[str, object]], arguments: Mapping[str, object]
) -> str | None:
    """Return the code of the first mismatch, or None when the call matches.

    The checks run in this order: a character that cannot be stored anywhere in
    the arguments, an undeclared argument, a missing required argument, then,
    for each value, its type, and for a string its length and its characters. A
    declared type that is unknown never matches, so a wrong declaration refuses
    the call.
    """
    if has_unstorable(arguments):
        return UNSTORABLE_CHARACTER
    if not isinstance(declaration, Mapping):
        return UNKNOWN_TYPE
    for name in arguments:
        if name not in declaration:
            return UNEXPECTED_ARGUMENT
    for name, declared in declaration.items():
        if not isinstance(declared, Mapping):
            return UNKNOWN_TYPE
        if name not in arguments:
            if declared.get("required", True):
                return MISSING_ARGUMENT
            continue
        declared_type = declared.get("type")
        check = _CHECKS.get(declared_type) if isinstance(declared_type, str) else None
        if check is None:
            return UNKNOWN_TYPE
        if not check(arguments[name]):
            return WRONG_TYPE
        if declared_type == "string":
            text_refusal = _check_text(declared, arguments[name])
            if text_refusal is not None:
                return text_refusal
    return None
