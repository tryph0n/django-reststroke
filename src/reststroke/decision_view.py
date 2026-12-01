import json
from dataclasses import dataclass

from django import forms
from django.utils import formats, timezone
from django.utils.translation import gettext_lazy as _

from reststroke.arrivals import ABOVE_RIGHTS
from reststroke.decisions import FINGERPRINT_MISMATCH
from reststroke.models import AuditEntry, Call
from reststroke.rules import (
    DAILY_BUDGET_USED_UP,
    RULE_EVALUATION_FAILED,
    SENDS_DATA_OUT,
    TOOL_TO_REVIEW,
)
from reststroke.statuses import CallStatus
from reststroke.utils.characters import show_lines

_NO_RULE_TEXT = _("No rule decides this call, so a person decides.")
_ASKED_TEXT = _("Rule %(rule)s asks a person to decide.")
_WAIT_TEXTS = {
    RULE_EVALUATION_FAILED: _(
        "Rule %(rule)s could not compare its argument, so a person decides."
    ),
    SENDS_DATA_OUT: _(
        "Rule %(rule)s accepts this call, but its tool sends data out, "
        "so a person decides."
    ),
    DAILY_BUDGET_USED_UP: _(
        "Rule %(rule)s accepts this call, but its daily budget is used up, "
        "so a person decides."
    ),
    TOOL_TO_REVIEW: _(
        "Rule %(rule)s accepts this call, but no person reviewed the current "
        "definition of its tool, so a person decides."
    ),
    FINGERPRINT_MISMATCH: _(
        "The call changed after it was accepted, so it waits again."
    ),
    ABOVE_RIGHTS: _(
        "Rule %(rule)s accepts this call, but the requester has no right to "
        "make calls to this tool, so a person decides."
    ),
}


class RefusalForm(forms.Form):
    """The reason of a refusal, checked the same way on each decision page.

    The reason is required, and a reason of white space only counts as none. It
    is not stripped: the agent receives the text as the person wrote it.
    """

    reason = forms.CharField(
        label=_("Reason (sent back to the agent with the refusal)"),
        help_text=_(
            "Warning: reststroke sends this reason back to the agent with the "
            "refusal. It can reach the requester and the AI provider through "
            "the agent, and stay in the conversation of the agent."
        ),
        widget=forms.Textarea(attrs={"rows": 4, "cols": 60}),
        strip=False,
        error_messages={"required": _("A reason is needed to refuse a call.")},
    )

    def clean_reason(self) -> str:
        """Reject a reason made only of white space.

        Returns:
            The reason, unchanged.

        Raises:
            ValidationError: If the reason has no character other than white
                space.
        """
        reason = self.cleaned_data["reason"]
        if not reason.strip():
            raise forms.ValidationError(
                self.fields["reason"].error_messages["required"], code="required"
            )
        return reason


@dataclass(frozen=True)
class DecisionView:
    """The content of the decision view of one call.

    It holds plain values only, so that any page can render it with the
    ``reststroke/decision_view.html`` partial, in the admin or outside it.

    Attributes:
        why_it_waits: The text that says why the call waits, or "".
        rule_citation: The pk of the rule that holds the call, as text, or "".
        above_rights: The mark of a call above the rights of its requester, or
            "" for a call within them.
        identity_rows: The label and the text of each field that names the call.
        rows: The label and the text of each field that the fingerprint covers
            and that the agent did not write, plus the message of the requester.
        agent_rows: The label and the text of each field that the agent wrote
            (the justification and the evidence), apart from ``rows``.
        arguments: The arguments of the call as indented JSON.

    Each text has its hidden characters shown as visible escapes, and keeps its
    line feeds.
    """

    why_it_waits: str
    rule_citation: str
    above_rights: str
    identity_rows: list[tuple[str, str]]
    rows: list[tuple[str, str]]
    agent_rows: list[tuple[str, str]]
    arguments: str


def _waiting_entry(call: Call) -> AuditEntry | None:
    """Return the last entry that made the call wait, or None.

    It is its arrival, or a forward that sent it back to pending.
    """
    return (
        call.audit_entries.filter(new_status=CallStatus.PENDING)
        .exclude(old_status=CallStatus.PENDING)
        .last()
    )


def _why_it_waits(entry: AuditEntry | None) -> str:
    """Return the plain text that says why the call waits, or "" if no entry says it.

    A code with no text shows the code.
    """
    if entry is None:
        return ""
    if not entry.reason_code:
        text = _ASKED_TEXT if entry.rule else _NO_RULE_TEXT
    elif entry.reason_code in _WAIT_TEXTS:
        text = _WAIT_TEXTS[entry.reason_code]
    else:
        return entry.reason_code
    return str(text) % {"rule": entry.rule}


def _deadline_text(call: Call) -> str:
    """Return the deadline in the current time zone and the active language."""
    if call.deadline is None:
        return ""
    return formats.date_format(timezone.localtime(call.deadline), "DATETIME_FORMAT")


def _shown(text: str) -> str:
    """Return the text with each hidden character as a visible escape.

    A line feed stays a line feed, so the page shows it as a line break.
    """
    return "\n".join(show_lines(text))


def _fingerprint_rows(call: Call) -> list[tuple[str, str]]:
    """Return the label and the text of each field that the agent did not write.

    They are fields that the fingerprint covers, and the message of the
    requester. The arguments are not in the rows: the view shows them as
    indented JSON.
    """
    values = (
        ("server_name", call.server_name),
        ("tool_name", call.tool_name),
        ("requester", call.requester.get_username()),
        ("requester_message", call.requester_message),
        ("deadline", _deadline_text(call)),
    )
    return [
        (Call._meta.get_field(name).verbose_name, _shown(text)) for name, text in values
    ]


def _agent_rows(call: Call) -> list[tuple[str, str]]:
    """Return the label and the text of each field that the agent wrote."""
    return [
        (_("justification"), _shown(call.justification)),
        (_("evidence (quoted by the agent, not verified)"), _shown(call.evidence)),
    ]


def _identity_rows(call: Call) -> list[tuple[str, str]]:
    """Return the label and the text that name the call on a decision page.

    The fingerprint does not cover them: they tell two calls apart.
    """
    return [
        (_("number"), str(call.pk)),
        (Call._meta.get_field("agent").verbose_name, call.agent.name),
        (
            Call._meta.get_field("session").verbose_name,
            _shown(call.session.reference),
        ),
        (
            Call._meta.get_field("origin_reference").verbose_name,
            _shown(call.origin_reference),
        ),
    ]


def build_decision_view(call: Call) -> DecisionView:
    """Return the content of the decision view of a call.

    Args:
        call: The call to show.
    """
    entry = _waiting_entry(call)
    return DecisionView(
        why_it_waits=_why_it_waits(entry),
        rule_citation=entry.rule if entry else "",
        above_rights=(
            str(Call.RightsClass.ABOVE.label)
            if call.rights_class == Call.RightsClass.ABOVE
            else ""
        ),
        identity_rows=_identity_rows(call),
        rows=_fingerprint_rows(call),
        agent_rows=_agent_rows(call),
        arguments=_shown(
            json.dumps(call.arguments, ensure_ascii=False, indent=2, sort_keys=True)
        ),
    )
