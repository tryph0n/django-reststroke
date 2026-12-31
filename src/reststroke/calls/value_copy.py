"""The value that a person copies to accept a call that no earlier call prepared.

When the main argument of a call has no precedent (``Precedents``), a person
accepts it only after they typed this value. This module says, for a call and the
answers of the reader, whether a copy is asked and which text to compare.
``decide()`` and the two decision pages use it, so that the pages offer the field
that the server asks for, and no other function holds the rule.

The text to copy is the text that the page shows (``argument_text()``, each hidden
character as an escape), without the spaces and the line breaks at both ends. A
character that the page shows as an escape is not a space. Nobody can type some
values well, so none is asked for them: a list, an object, an empty text, a text
of spaces only and a text of several lines. The lines are those that the page
shows, and the ends are cut first, so a line break after an address does not
avoid the copy.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from django.views.decorators.debug import sensitive_variables

from reststroke.calls.argument_text import argument_text
from reststroke.calls.precedents import compared_argument
from reststroke.models import Call
from reststroke.utils.characters import show_lines

_ENDS = " \n"
_TYPED_ENDS = " \r\n"


@dataclass(frozen=True)
class ValueToCopy:
    """What the copy of the value of a call asks.

    Attributes:
        text: The text to type, or None when no copy is asked: the tool compares
            no value, the value has a precedent, or nobody can type it well.
        answered: False when the call has a value to compare and the query gave
            no answer for it (a right or a level rule changed between two reads).
            Then ``is_copied()`` is False for any text.
    """

    text: str | None
    answered: bool = True

    @property
    def asked(self) -> bool:
        """Whether the person must type a value to accept the call."""
        return self.text is not None


def value_to_copy(call: Call, has_precedent: Mapping[int, bool]) -> ValueToCopy:
    """Return whether the reader must copy the main argument of the waiting call.

    The call must wait, and the answers must be those of a reader who may decide
    it (``Precedents``): for any other call there is no answer, so ``answered`` is
    False. It takes the answers that the caller already read, so that a page adds
    no query to the ones that its facts need.

    Args:
        call: The call, with its ``tool`` readable.
        has_precedent: ``Precedents.has_precedent()`` of the reader for this call.
    """
    name = compared_argument(call.tool) if call.tool else ""
    arguments = call.arguments
    if not name or not isinstance(arguments, dict) or name not in arguments:
        return ValueToCopy(None)
    found = has_precedent.get(call.pk)
    if found:
        return ValueToCopy(None)
    return ValueToCopy(_typable_text(arguments[name]), answered=found is not None)


@sensitive_variables("typed")
def is_copied(asked: ValueToCopy, typed: str | None) -> bool:
    """Return whether the typed text lets the person accept the call.

    It is False for a call with no answer, and for a call that needs a copy when
    nothing was typed (``None``), so a caller that gives no text gets a refusal.
    The typed text is cut at both ends of spaces, line feeds and carriage returns:
    a form sends a line break as a carriage return and a line feed. The text to
    copy never holds a carriage return, because the page shows it as an escape.

    Args:
        asked: The result of ``value_to_copy()``.
        typed: The text that the person typed, or None when the caller gave none.
    """
    if not asked.answered:
        return False
    return asked.text is None or (
        typed is not None and typed.strip(_TYPED_ENDS) == asked.text
    )


def _typable_text(value: object) -> str | None:
    """Return the text to copy for a value, or None when nobody can type it well."""
    if isinstance(value, list | dict) or value == "":
        return None
    shown = "\n".join(show_lines(argument_text(value))).strip(_ENDS)
    return shown if shown and "\n" not in shown else None
