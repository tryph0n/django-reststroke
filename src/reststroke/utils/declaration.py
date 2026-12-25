"""The declared arguments of a tool, and the check of a call against them.

``Tool.arguments`` maps each argument name to ``{"type": ..., "required": ...}``.
``type`` is one of ``string``, ``integer``, ``number``, ``boolean``, ``object``
and ``array``, or ``any`` for a value of free shape. ``required`` (true by
default) refuses a call that leaves the argument out. A call must name only
declared arguments, so an empty declaration is a tool with no argument.

A ``string``, ``object``, ``array`` or ``any`` argument can also declare
``max_length`` (a number of characters; no limit when absent), ``allow_control``,
``allow_format`` and ``allow_bidi`` (all false by default; each must be a
boolean). The keys apply to each text of the argument: the value of a ``string``,
or every string inside an ``object``, ``array`` or ``any`` value, keys included,
at any depth. ``max_length`` limits each text, not the whole argument. A text
with a control character (Unicode category ``Cc``, the line break included, and
U+2028 and U+2029) is refused unless ``allow_control`` is true; a text with a
bidirectional control (U+061C, U+200E, U+200F, U+202A to U+202E, U+2066 to
U+2069, such as U+202E) is refused unless ``allow_bidi`` is true; a text with
another format character (``Cf``, or a ``Default_Ignorable_Code_Point`` such as
U+200D, U+3164 or U+FE0F; see ``characters``) is refused unless ``allow_format``
is true. U+0000 and surrogate code points are refused in every text of a call,
whatever the declaration says.

A ``string`` argument can also declare ``target`` (a boolean, false by default):
its value names a record, and the requester must be able to see that record
(``rights.target_refusal()``). ``target`` on another type, or a value that is
not a boolean, breaks the declaration. For a tool that
``RESTSTROKE_TARGET_VERSION`` names, the forward also refuses a call whose record
changed since the arrival (``rights.target_version_refusal()``).

``declaration_errors()`` says what breaks a declaration, so that the person who
saves a tool learns it before a call is refused (#187). It is stricter than the
check of a call: ``required`` must be a boolean, and a key that the type does
not take is a fault, because a misspelt key would otherwise do nothing.

A declaration can still be stored with a fault, for example by a data
migration. ``check_arguments()`` then refuses a call with ``unknown_type``,
unless an earlier check refuses it first, for these faults only. A call that
leaves out a required argument (the default) gets ``missing_argument`` even
when its entry is a mapping with one of the other faults, so that entry
refuses each call:

- a declaration or an entry that is not a mapping, whatever the call sends;
- for an argument that the call sends, a type that is not one of the types
  above, or a ``target`` that is not a boolean or is true on a type other than
  ``string``;
- for a value of the right type that the call sends to a ``string``,
  ``object``, ``array`` or ``any`` argument, a ``max_length`` that is
  neither null nor an integer of 0 or more, or an ``allow_*`` flag that is not a boolean.

The check ignores each other fault that ``declaration_errors()`` finds, such as
a misspelt key or a ``max_length`` on an ``integer``, and it reads a
``required`` that is not a boolean by its truth value.
"""

from collections.abc import Mapping

from django.utils.translation import gettext as _

from reststroke.utils import characters
from reststroke.utils.text import has_unstorable, iter_texts

# A required argument is absent from the call.
MISSING_ARGUMENT = "missing_argument"
# The call names an argument that the tool does not declare.
UNEXPECTED_ARGUMENT = "unexpected_argument"
# The value of an argument is not of its declared type.
WRONG_TYPE = "wrong_type"
# The declaration has a fault that the check of a call finds: the module
# docstring lists these faults and when each one refuses a call.
UNKNOWN_TYPE = "unknown_type"
# A text of the call holds U+0000 or a surrogate code point, which PostgreSQL
# cannot store: an argument name, or a text inside an argument, whatever its type.
UNSTORABLE_CHARACTER = "unstorable_character"
# A text of an argument is longer than the declared ``max_length``.
TEXT_TOO_LONG = "text_too_long"
# A text of an argument holds a control, format or bidirectional character that
# the tool does not allow.
CHARACTER_NOT_ALLOWED = "character_not_allowed"

_KINDS = (characters.CONTROL, characters.FORMAT, characters.BIDI)
# The types whose texts get the check of length and characters.
_TEXT_TYPES = frozenset({"string", "object", "array", "any"})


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


# The keys that each type takes, besides "type" and "required".
_TEXT_KEYS = frozenset({"max_length", *(f"allow_{kind}" for kind in _KINDS)})
_TYPE_KEYS = {
    "string": _TEXT_KEYS | {"target"},
    **dict.fromkeys(("integer", "number", "boolean"), frozenset()),
    **dict.fromkeys(("object", "array", "any"), _TEXT_KEYS),
}
_BOOLEAN_KEYS = frozenset({"required", "target", *(f"allow_{kind}" for kind in _KINDS)})


def _is_length(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def declaration_errors(declaration: object) -> list[str]:
    """Return what breaks a declaration, one text for each fault.

    Args:
        declaration: The value of ``Tool.arguments``.

    Returns:
        The faults in the active language; an empty list for a good
        declaration.
    """
    if has_unstorable(declaration):
        return [
            _(
                "The declaration has U+0000 or a surrogate code point, which "
                "cannot be stored."
            )
        ]
    if not isinstance(declaration, Mapping):
        return [
            _(
                "The declaration must be an object that maps each argument name "
                "to its declaration."
            )
        ]
    errors = []
    for name, declared in declaration.items():
        errors.extend(_argument_errors(name, declared))
    return errors


def _argument_errors(name: str, declared: object) -> list[str]:
    if not isinstance(declared, Mapping):
        return [
            _('Argument "%(name)s": its declaration must be an object.')
            % {"name": name}
        ]
    declared_type = declared.get("type")
    if not isinstance(declared_type, str) or declared_type not in _TYPE_KEYS:
        types = ", ".join(_TYPE_KEYS)
        return [
            _('Argument "%(name)s": the type must be one of %(types)s.')
            % {"name": name, "types": types}
        ]
    errors = []
    for key, value in declared.items():
        names = {"name": name, "key": key, "type": declared_type}
        if key not in {"type", "required"} | _TYPE_KEYS[declared_type]:
            errors.append(
                _(
                    'Argument "%(name)s": the type %(type)s does not take the key '
                    "%(key)s."
                )
                % names
            )
        elif key in _BOOLEAN_KEYS and not isinstance(value, bool):
            errors.append(
                _('Argument "%(name)s": %(key)s must be true or false.') % names
            )
        elif key == "max_length" and value is not None and not _is_length(value):
            errors.append(
                _('Argument "%(name)s": max_length must be an integer of 0 or more.')
                % names
            )
    return errors


def _text_rules(declared: Mapping[str, object]) -> tuple[int | None, dict] | None:
    """Return the max length and the allow flags of a declaration, or None if broken."""
    max_length = declared.get("max_length")
    if max_length is not None and not _is_length(max_length):
        return None
    flags = {kind: declared.get(f"allow_{kind}", False) for kind in _KINDS}
    if not all(isinstance(flag, bool) for flag in flags.values()):
        return None
    return max_length, flags


def _check_texts(rules: tuple[int | None, dict], value: object) -> str | None:
    """Check each text of a value, and return the code of the first bad one."""
    max_length, flags = rules
    for text in iter_texts(value):
        if max_length is not None and len(text) > max_length:
            return TEXT_TOO_LONG
        for character in text:
            kind = characters.kind_of(character)
            if kind is not None and not flags[kind]:
                return CHARACTER_NOT_ALLOWED
    return None


def is_target(declared: Mapping[str, object]) -> bool:
    """Say whether one declared argument is a target (``"target": True``)."""
    return declared.get("target") is True


def target_arguments(
    declaration: Mapping[str, Mapping[str, object]], arguments: Mapping[str, object]
) -> dict[str, object]:
    """Return the target arguments that the call sends, as name to value.

    The call must already match the declaration (``check_arguments()``), so
    each value is a string. The order is the one of the declaration.
    """
    return {
        name: arguments[name]
        for name, declared in declaration.items()
        if is_target(declared) and name in arguments
    }


def target_values(
    declaration: Mapping[str, Mapping[str, object]], arguments: Mapping[str, object]
) -> list[object]:
    """Return the values of the target arguments that the call sends.

    The call must already match the declaration (``check_arguments()``), so
    each value is a string.
    """
    return list(target_arguments(declaration, arguments).values())


def check_arguments(
    declaration: Mapping[str, Mapping[str, object]], arguments: Mapping[str, object]
) -> str | None:
    """Return the code of the first mismatch, or None when the call matches.

    The checks run in this order: a character that cannot be stored anywhere in
    the arguments, a declaration that is not a mapping, an undeclared argument,
    then each declared argument in the order of the declaration. For each one: an entry that is not a mapping, a
    missing required argument (an optional one that the call leaves out ends
    here), its ``target`` and its type, the type of its value, then, for a text
    type (``string``, ``object``, ``array``, ``any``), its text keys and the
    length and the characters of each text inside it. The module docstring
    lists the faults of a declaration that refuse a call.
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
        target = declared.get("target", False)
        if not isinstance(target, bool) or (
            target and declared.get("type") != "string"
        ):
            return UNKNOWN_TYPE
        declared_type = declared.get("type")
        check = _CHECKS.get(declared_type) if isinstance(declared_type, str) else None
        if check is None:
            return UNKNOWN_TYPE
        if not check(arguments[name]):
            return WRONG_TYPE
        if declared_type in _TEXT_TYPES:
            rules = _text_rules(declared)
            if rules is None:
                return UNKNOWN_TYPE
            text_refusal = _check_texts(rules, arguments[name])
            if text_refusal is not None:
                return text_refusal
    return None
