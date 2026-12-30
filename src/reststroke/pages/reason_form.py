"""Why a person refuses: the reasons, one button each, and the details.

The page of one call, in the inbox and in the admin, and the page that refuses
several calls at once use this form. ``reststroke/reasons.html`` shows it, inside
the ``<form>`` of the page.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from django import forms
from django.contrib.auth.models import AbstractUser
from django.utils.functional import cached_property
from django.utils.html import format_html
from django.utils.text import normalize_newlines
from django.utils.translation import gettext, pgettext_lazy
from django.utils.translation import gettext_lazy as _

from reststroke.calls.decisions import (
    AGAINST_POLICY,
    NOT_REQUESTED,
    OTHER,
    REASONS_WITH_DETAILS,
    WRONG_VALUE,
)
from reststroke.models import Call
from reststroke.pages.decision_view import argument_names
from reststroke.pages.reasons import REASON_LABELS
from reststroke.utils.characters import show_hidden

# With more arguments, a button for each one would hide the other reasons.
MAX_ARGUMENT_BUTTONS = 4
# The fields that the button of a reason posts.
REASON_FIELD = "reason"
ARGUMENT_FIELD = "wrong"

_NO_REASON = "no_reason"
_NO_DETAILS = "no_details"
_TOP_LINES = {
    _NO_REASON: _("Nothing is sent: choose a reason to refuse."),
    _NO_DETAILS: _("Nothing is sent: this reason needs details."),
}


@dataclass(frozen=True)
class ReasonButton:
    """One button that refuses with a reason.

    Attributes:
        code: The code of the reason, one of ``PERSON_REASONS``.
        text: The text of the button, "" for the button of an argument, which the
            template writes with the name.
        argument: The stored name of the argument whose value is wrong, or None.
    """

    code: str
    text: str = ""
    argument: str | None = None

    @property
    def name(self) -> str:
        """The field that the button posts."""
        return REASON_FIELD if self.argument is None else ARGUMENT_FIELD

    @property
    def value(self) -> str:
        """The value that the button posts."""
        return self.code if self.argument is None else self.argument

    @property
    def label(self) -> str:
        """The reason as each page shows it after the decision."""
        return str(REASON_LABELS[self.code])

    @property
    def needs_details(self) -> bool:
        """Whether the person must write details. The name of an argument is one."""
        return self.argument is None and self.code in REASONS_WITH_DETAILS

    def pressed_in(self, posted: Mapping[str, str]) -> bool:
        """Return whether the posted data come from this button.

        A browser posts each line feed of a value as CR LF, so the two sides are
        compared with the same line feeds.
        """
        return self.name in posted and normalize_newlines(
            posted[self.name]
        ) == normalize_newlines(self.value)


def _reason_buttons(arguments: Sequence[str] | None) -> list[ReasonButton]:
    """Return the buttons to show. ``arguments`` is the one of ``ReasonForm``."""
    if arguments is None or len(arguments) > MAX_ARGUMENT_BUTTONS:
        wrong = [ReasonButton(WRONG_VALUE, gettext("A value is wrong (say which one)"))]
    else:
        wrong = [ReasonButton(WRONG_VALUE, argument=name) for name in arguments]
    return [
        ReasonButton(NOT_REQUESTED, str(REASON_LABELS[NOT_REQUESTED])),
        *wrong,
        ReasonButton(AGAINST_POLICY, str(REASON_LABELS[AGAINST_POLICY])),
        ReasonButton(OTHER, gettext("Other (give details)")),
    ]


class ReasonForm(forms.Form):
    """The reason of a refusal and its details, checked the same way on each page.

    It accepts only a reason that it shows as a button, so the name of an argument
    that the call does not have, or has no more, is no reason. ``decide()`` keeps
    the last word: this form only gives its errors a text and a place.

    Once valid, ``cleaned_data`` holds what ``decide()`` takes: ``reason_code``, and
    ``details``, which start with the name of the wrong argument.

    Attributes:
        guarantee: What a click does and what the agent gets.
    """

    details = forms.CharField(
        label=_("Details, optional"),
        label_suffix="",
        required=False,
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
    )

    def __init__(
        self,
        data: Mapping[str, str] | None = None,
        *,
        arguments: Sequence[str] | None,
        guarantee: str,
        readers: str,
        typed: Mapping[str, str] | None = None,
    ) -> None:
        """Make the form for the calls of one page.

        Args:
            data: The posted data to check. The form then shows its errors.
            arguments: The stored names of the arguments of the call, in the order
                of the page. None for several calls: one button then serves every
                wrong value.
            guarantee: What a click does and what the agent gets.
            readers: The text under the details, which says who reads them.
            typed: The posted data of a page that comes back for another cause than
                this form. The text and the choice stay, with no error, and the
                person refuses with a new click.
        """
        super().__init__(data, initial={"details": (typed or {}).get("details", "")})
        self.guarantee = guarantee
        self.fields["details"].help_text = readers
        self.buttons = _reason_buttons(arguments)
        self._posted = data if data is not None else typed or {}
        if self.chosen and self.chosen.needs_details:
            self.fields["details"].label = pgettext_lazy(
                "reason for a refusal", "Details"
            )

    @cached_property
    def chosen(self) -> ReasonButton | None:
        """The button that the person pressed, or None."""
        return next((b for b in self.buttons if b.pressed_in(self._posted)), None)

    @property
    def comes_back(self) -> bool:
        """Whether the person already wrote or chose something, so the form shows."""
        return bool(self.is_bound or self.chosen or self.initial["details"])

    def clean(self) -> dict[str, Any]:
        """Check the reason, then the details that it needs."""
        cleaned = super().clean()
        if self.chosen is None:
            raise forms.ValidationError(
                _("Choose a reason to refuse."), code=_NO_REASON
            )
        if "details" not in cleaned:
            return cleaned
        parts = [self.chosen.argument, cleaned["details"]]
        details = ": ".join(part for part in parts if part)
        if self.chosen.code in REASONS_WITH_DETAILS and not details.strip():
            self.add_error(
                "details",
                forms.ValidationError(
                    _("This reason needs details."), code=_NO_DETAILS
                ),
            )
            return cleaned
        return {"reason_code": self.chosen.code, "details": details}

    def for_decide(self) -> tuple[str, str]:
        """Return the code and the details to give to ``decide()``.

        After an error they are empty. ``decide()`` checks the right, the status and
        the content before the reason, then raises ``InvalidReason``: only then does
        the page show the errors of this form. So an error of the form tells nothing
        of the call to a person who may not decide it, and a call that waits no more
        or whose content changed says so first.
        """
        if not self.is_valid():
            return "", ""
        return self.cleaned_data["reason_code"], self.cleaned_data["details"]

    def top_line(self) -> str:
        """Return the message of the page after an error, with a link to its place."""
        field, errors = next(iter(self.errors.as_data().items()))
        error = errors[0]
        return format_html(
            '{} <a href="#{}">{}</a>',
            _TOP_LINES.get(error.code) or error.messages[0],
            self["details"].auto_id if field == "details" else "reststroke-why_error",
            gettext("Correct it"),
        )

    def details_field(self) -> str:
        """Return the field of the details, tied to the texts that explain it.

        After an error on the details, the field takes the focus.
        """
        field = self["details"]
        failed = bool(field.errors)
        described = [f"{field.auto_id}_helptext"]
        if self.chosen:
            described.insert(0, "reststroke-choice")
        if failed:
            described.append(f"{field.auto_id}_error")
        attributes = {"aria-describedby": " ".join(described), "autofocus": failed}
        return field.as_widget(attrs=attributes)


def reason_form(
    call: Call,
    reader: AbstractUser,
    data: Mapping[str, str] | None = None,
    *,
    typed: Mapping[str, str] | None = None,
) -> ReasonForm:
    """Return the form that refuses one call.

    Args:
        call: The call, as stored now.
        reader: The person who may decide the call.
        data: See ``ReasonForm``.
        typed: See ``ReasonForm``.
    """
    if call.requester_id == reader.pk:
        readers = gettext("Read by the persons who can open the call, with your name.")
    else:
        readers = gettext(
            "Read by {who} and by the persons who can open the call, with your name."
        ).format(who=show_hidden(call.requester.get_username()))
    arguments = argument_names(call)
    if arguments:
        # The name of the argument alone does not help the requester to correct it.
        hint = gettext("For a wrong value, say what is wrong with it.")
        readers = f"{readers} {hint}"
    return ReasonForm(
        data,
        arguments=arguments,
        guarantee=gettext(
            "One click refuses for good. The agent gets only the reason."
        ),
        readers=readers,
        typed=typed,
    )
