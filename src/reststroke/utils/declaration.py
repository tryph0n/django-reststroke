"""The declared arguments of a tool, and the check of a call against them.

``Tool.arguments`` maps each argument name to ``{"type": ..., "required": ...}``.
``type`` is one of ``string``, ``integer``, ``number``, ``boolean``, ``object``
and ``array``, or ``any`` for a value of free shape. ``required`` (true by
default) refuses a call that leaves the argument out. A call must name only
declared arguments, so an empty declaration is a tool with no argument.
"""

from collections.abc import Mapping

# A required argument is absent from the call.
MISSING_ARGUMENT = "missing_argument"
# The call names an argument that the tool does not declare.
UNEXPECTED_ARGUMENT = "unexpected_argument"
# The value of an argument is not of its declared type.
WRONG_TYPE = "wrong_type"
# The declaration is broken: not a mapping, an entry that is not a mapping, or
# a type that is not one of the types above.
UNKNOWN_TYPE = "unknown_type"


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


def check_arguments(
    declaration: Mapping[str, Mapping[str, object]], arguments: Mapping[str, object]
) -> str | None:
    """Return the code of the first mismatch, or None when the call matches.

    The checks run in this order: an undeclared argument, a missing required
    argument, then the type of each value. A declared type that is unknown
    never matches, so a wrong declaration refuses the call.
    """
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
    return None
