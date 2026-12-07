import json
from dataclasses import dataclass
from datetime import datetime

from django import forms
from django.db.models import Q
from django.utils import formats, timezone
from django.utils.translation import gettext_lazy as _

from reststroke.calls.arrivals import ABOVE_RIGHTS, refusal_of
from reststroke.calls.decisions import FINGERPRINT_MISMATCH
from reststroke.models import AuditEntry, Call
from reststroke.rules.evaluation import (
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
        sends_data_out: True when the tool of the call has the mark "sends data
            out" as it is now, or when the tool is gone (a tool with no known
            mark counts as marked, as the default of the field does).
        why_it_waits: The text that says why the call waits, or "".
        rule_citation: The pk of the rule that holds the call, as text, or "".
        above_rights: The mark of a call above the rights of its requester, or
            "" for a call within them.
        identity_rows: The label and the text of each field that names the call.
        rows: The label and the text of each field that the fingerprint covers
            and that the agent did not write, apart from the message of the
            requester and the arguments.
        requester_message: The message of the requester, as the agent sent it.
        call_name: The server and the tool of the call, as ``server/tool``.
        agent_rows: The label and the text of each field that the agent wrote
            (the justification and the evidence), apart from ``rows``.
        argument_rows: The key and the text of each top-level argument, in
            sorted order of the keys (see ``argument_rows``).
        arguments: The arguments of the call as indented JSON.
        earlier_refusals: The time and the reason of each earlier refusal of a
            call to the same tool in the same session, newest first. The
            reason is the one that the agent received with "no": the text of a
            person or of a rule, or else a code, as the gate gets it.

    Each text has its hidden characters shown as visible escapes, and keeps its
    line feeds.
    """

    sends_data_out: bool
    why_it_waits: str
    rule_citation: str
    above_rights: str
    identity_rows: list[tuple[str, str]]
    rows: list[tuple[str, str]]
    requester_message: str
    call_name: str
    agent_rows: list[tuple[str, str]]
    argument_rows: list[tuple[str, str]]
    arguments: str
    earlier_refusals: list[tuple[str, str]]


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


def _time_text(moment: datetime | None) -> str:
    """Return the time in the current time zone and the active language."""
    if moment is None:
        return ""
    return formats.date_format(timezone.localtime(moment), "DATETIME_FORMAT")


def _shown(text: str) -> str:
    """Return the text with each hidden character as a visible escape.

    A line feed stays a line feed, so the page shows it as a line break.
    """
    return "\n".join(show_lines(text))


def _fingerprint_rows(call: Call) -> list[tuple[str, str]]:
    """Return the label and the text of each field that the agent did not write.

    They are fields that the fingerprint covers. The message of the requester
    and the arguments are not in the rows: the view shows them apart.
    """
    values = (
        ("server_name", call.server_name),
        ("tool_name", call.tool_name),
        ("requester", call.requester.get_username()),
        ("deadline", _time_text(call.deadline)),
    )
    return [
        (Call._meta.get_field(name).verbose_name, _shown(text)) for name, text in values
    ]


def argument_rows(arguments: dict | None) -> list[tuple[str, str]]:
    """Return the key and the text of each top-level argument, keys sorted.

    A string shows as text (an empty string as ``""``), any other value as
    compact JSON. Each key and each value has its hidden characters shown as
    visible escapes. The whole value stays: nothing is cut.

    Args:
        arguments: The arguments of a call. The field allows null.

    Returns:
        One pair for each key, or an empty list for no argument.
    """
    if not arguments:
        return []
    return [(_shown(key), _argument_text(arguments[key])) for key in sorted(arguments)]


def _argument_text(value: object) -> str:
    """Return the text of one argument value, as ``argument_rows`` shows it."""
    if value == "":
        return '""'
    if isinstance(value, str):
        return _shown(value)
    return _shown(
        json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    )


def _agent_rows(call: Call) -> list[tuple[str, str]]:
    """Return the label and the text of each field that the agent wrote."""
    return [
        (_("justification"), _shown(call.justification)),
        (
            _("evidence (quoted by the agent, not verified)"),
            _shown(call.evidence) or _("The agent cites no evidence."),
        ),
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


def _earlier_refusals(call: Call) -> list[tuple[str, str]]:
    """Return the time and the reason of each earlier refusal, newest first.

    They are the refused calls of the same session to the same server name and
    tool name that arrived before the call: an earlier ``created_at``, or the
    same one and a lower pk. An expired call, or an arrival that was refused
    before it was stored, is not among them. The sort key is the time of the
    refusal that the page shows, then the pk of the call, newest first. It runs
    three queries, whatever the number of refusals.
    """
    calls = (
        Call.objects.filter(
            session=call.session_id,
            server_name=call.server_name,
            tool_name=call.tool_name,
            status=CallStatus.REFUSED,
        )
        .filter(
            Q(created_at__lt=call.created_at)
            | Q(created_at=call.created_at, pk__lt=call.pk)
        )
        .select_related("tool")
        .prefetch_related("decisions", "audit_entries")
    )
    refusals = sorted(
        ((*refusal_of(earlier), earlier.pk) for earlier in calls),
        key=lambda refusal: (refusal[1], refusal[2]),
        reverse=True,
    )
    return [(_time_text(moment), _shown(reason)) for reason, moment, _pk in refusals]


def build_decision_view(call: Call) -> DecisionView:
    """Return the content of the decision view of a call.

    Args:
        call: The call to show.
    """
    entry = _waiting_entry(call)
    return DecisionView(
        sends_data_out=call.tool is None or call.tool.sends_data_out,
        why_it_waits=_why_it_waits(entry),
        rule_citation=entry.rule if entry else "",
        above_rights=(
            str(Call.RightsClass.ABOVE.label)
            if call.rights_class == Call.RightsClass.ABOVE
            else ""
        ),
        identity_rows=_identity_rows(call),
        rows=_fingerprint_rows(call),
        requester_message=_shown(call.requester_message),
        call_name=f"{_shown(call.server_name)}/{_shown(call.tool_name)}",
        agent_rows=_agent_rows(call),
        argument_rows=argument_rows(call.arguments),
        arguments=_shown(
            json.dumps(call.arguments, ensure_ascii=False, indent=2, sort_keys=True)
        ),
        earlier_refusals=_earlier_refusals(call),
    )
