"""The field in which a person copies the value of a call to accept it.

The inbox and the admin show it above the button "Accept" when ``value_to_copy()``
asks for a copy. ``decide()`` holds the rule; this module only gives the page what
it needs: the name of the argument, the text that the person typed, and the error
to show, with a text that is true when the check gave no answer.
"""

from dataclasses import dataclass, field

from django.contrib.auth.models import AbstractUser
from django.utils.html import format_html
from django.utils.translation import gettext
from django.views.decorators.debug import sensitive_variables

from reststroke.calls.decisions import VALUE_NOT_COPIED
from reststroke.calls.precedents import Precedents, compared_argument
from reststroke.calls.value_copy import ValueToCopy, is_copied, value_to_copy
from reststroke.models import Call
from reststroke.pages.decision_messages import click_message
from reststroke.rules.in_force import rules_in_force

COPY_FIELD = "copied_value"
CHECK_COPY = "check_copy"
FIELD_ID = "reststroke-copied-value"
ERROR_ID = "reststroke-copied-value_error"
VERIFIED_ID = "reststroke-copied-value_right"

NOT_THE_VALUE = "not_the_value"
NOT_CHECKED = "not_checked"


@dataclass(frozen=True)
class CopyField:
    """What the template shows of the copy.

    Attributes:
        asked: What ``value_to_copy()`` gave for the call.
        argument: The stored name of the argument to copy, "" when none.
        typed: The text that the person typed, kept when the page comes back. It is
            out of the repr, so that an error report of Django does not show it.
        error: ``NOT_THE_VALUE``, ``NOT_CHECKED`` or "" for no error.
        verified: True when the person asked to check the copy and it is right.
    """

    asked: ValueToCopy
    argument: str = ""
    typed: str = field(default="", repr=False)
    error: str = ""
    verified: bool = False

    @property
    def shown(self) -> bool:
        """Whether the page shows the field."""
        return self.asked.asked

    @property
    def error_text(self) -> str:
        """The text under the field, "" for no error."""
        if self.error == NOT_THE_VALUE:
            return gettext("This is not the value of the call.")
        if self.error == NOT_CHECKED:
            return gettext("The value could not be checked: try again.")
        return ""

    @property
    def described_by(self) -> str:
        """The id of the text under the field (error or right copy), "" for none."""
        if self.error:
            return ERROR_ID
        return VERIFIED_ID if self.verified else ""


@sensitive_variables("typed")
def copy_field(
    call: Call,
    asked: ValueToCopy,
    typed: str | None = None,
    *,
    refused: bool = False,
) -> CopyField:
    """Return the field for a call, with the error that its typed text deserves.

    Args:
        call: The call, with its ``tool`` readable.
        asked: ``value_to_copy()`` of the call, read now.
        typed: The text that came with the click, or None when the page is new.
        refused: True when ``decide()`` refused this text with ``VALUE_NOT_COPIED``.
            A text that matches now was then refused for a cause that changed
            between the two reads, so the page does not call it wrong.
    """
    argument = compared_argument(call.tool) if call.tool else ""
    if typed is None:
        return CopyField(asked, argument)
    if not asked.answered:
        error = NOT_CHECKED
    elif not is_copied(asked, typed):
        error = NOT_THE_VALUE
    elif refused:
        error = NOT_CHECKED
    else:
        return CopyField(asked, argument, typed, verified=True)
    return CopyField(asked, argument, typed, error)


@sensitive_variables("typed")
def copy_field_now(
    call: Call,
    reader: AbstractUser,
    typed: str,
    *,
    refused: bool,
) -> CopyField:
    """Return the field for a text that came with a click, from a new read.

    It makes the query of the precedents again, so a page that comes back after
    a refusal says what is true now.
    """
    rules = rules_in_force([call.tool_id])[call.tool_id]
    answers = Precedents(reader, [call], {call.tool_id: rules}).has_precedent()
    return copy_field(call, value_to_copy(call, answers), typed, refused=refused)


def top_line(field: CopyField) -> str:
    """Return the message at the top of the page after a copy that failed.

    It links to the field when the page shows it.
    """
    if field.error == NOT_THE_VALUE:
        text = click_message(VALUE_NOT_COPIED)
    else:
        text = gettext(
            "Nothing is sent: reststroke could not check the value of the call."
        )
    if not field.shown:
        return text
    return format_html('{} <a href="#{}">{}</a>', text, FIELD_ID, gettext("Correct it"))
