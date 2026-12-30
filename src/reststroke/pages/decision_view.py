import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import NamedTuple

from django import forms
from django.contrib.auth.models import AbstractUser
from django.db.models import Prefetch, Q, prefetch_related_objects
from django.utils import formats, timezone
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from reststroke.calls.arrivals import refusals_of
from reststroke.calls.decisions import FINGERPRINT_MISMATCH, is_approval
from reststroke.models import AgentToolRight, AuditEntry, Call, Decision, Rule
from reststroke.pages.long_values import (
    LARGE_MAIN_CHARACTERS,
    is_long,
    short_text,
    size_text,
)
from reststroke.pages.reasons import EMPTIED_TEXT, page_reason
from reststroke.rights import call_access, call_visibility, covering_rights
from reststroke.rules.evaluation import (
    ABOVE_RIGHTS,
    AGENT_WITHOUT_RIGHT,
    DAILY_BUDGET_USED_UP,
    RULE_EVALUATION_FAILED,
    SENDS_DATA_OUT,
    SEVERAL_APPROVALS,
    TOOL_TO_REVIEW,
    Requirements,
    RuleSource,
)
from reststroke.rules.in_force import requirements_now, rules_in_force
from reststroke.statuses import CallStatus
from reststroke.utils.characters import show_hidden, show_lines
from reststroke.utils.declaration import declaration_errors, target_arguments

EARLIER_CALLS_SHOWN = 20

_NO_RULE_TEXT = _("No rule decides this call, so a person decides.")
_ASKED_TEXT = _("Rule %(rule)s asks a person to decide.")
_WAIT_TEXTS = {
    RULE_EVALUATION_FAILED: _(
        "Rule %(rule)s could not compare its argument, so a person decides."
    ),
    SENDS_DATA_OUT: _(
        "Rule %(rule)s accepts this call, but its tool may send data out, so a "
        "person decides."
    ),
    DAILY_BUDGET_USED_UP: _(
        "Rule %(rule)s accepts this call, but its daily budget is used up, "
        "so a person decides."
    ),
    TOOL_TO_REVIEW: _(
        "Rule %(rule)s accepts this call, but no person reviewed the current "
        "definition of its tool, so a person decides."
    ),
    SEVERAL_APPROVALS: _(
        "Rule %(rule)s accepts this call, but its tool needs the approval of "
        "several persons, so persons decide."
    ),
    FINGERPRINT_MISMATCH: _(
        "The call changed after it was accepted, so it waits again."
    ),
    ABOVE_RIGHTS: _(
        "Rule %(rule)s accepts this call, but the requester may not use this "
        "tool, so a person decides."
    ),
    AGENT_WITHOUT_RIGHT: _(
        "Rule %(rule)s accepts this call, but the agent has no right to use "
        "this tool, so a person decides."
    ),
}


class RefusalForm(forms.Form):
    """The reason of a refusal, checked the same way on each decision page.

    The reason is required, and a reason of white space only counts as none. It
    is not stripped: the text is stored as the person wrote it.
    """

    reason = forms.CharField(
        label=_("Reason (sent back to the agent with the refusal)"),
        help_text=_(
            "Warning: reststroke sends this reason back to the agent with the "
            "refusal, and the requester can read it with your name. It can "
            "reach the AI provider through the agent, and stay in the "
            "conversation of the agent."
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


SHOW_NEW_CONTENT = "show_new_content"


def refusal_form_again(posted: Mapping[str, str]) -> RefusalForm:
    """Return the refusal form of a page that comes back with the typed reason.

    The page comes back when the person asked for the new content of a call that
    changed (the button named ``SHOW_NEW_CONTENT``), and when a refusal came too
    late. The form is not bound: it shows no error, and the person decides with a
    new click.

    Args:
        posted: The data of the request that the person sent.
    """
    return RefusalForm(initial={"reason": posted.get("reason", "")})


@dataclass(frozen=True)
class EarlierCall:
    """One earlier call of the session, as a row of the decision view.

    Attributes:
        visible: False when the reader may not see the call: every other field
            is then "".
        time: The time of arrival.
        name: The server and the tool, as ``server/tool``, as copied on the
            call.
        status: The status of the call, with its outcome when it was forwarded
            (see ``status_text()``).
        decided_by: Who decided, when the last decision gave the status of the
            call, else "" (see ``deciders_text``).
        requester: The requester, only when it differs from that of the viewed
            call, else "".
        refused: True when the status of the call is refused.
        hour: The hour of arrival, with the date when it is not the day of the
            viewed call (the inbox page shows this one).
        sentence: The sentence that an administrator wrote for the tool, or the
            name of the call when nobody wrote one (the inbox page shows this
            one).
    """

    visible: bool
    time: str = ""
    name: str = ""
    status: str = ""
    decided_by: str = ""
    requester: str = ""
    refused: bool = False
    hour: str = ""
    sentence: str = ""


class ApprovalState(NamedTuple):
    """What a page says of the approvals of a pending call that needs several.

    Attributes:
        needed: The number of approvals that the call needs, above 1.
        approvers: The name of each person whose acceptance counts for the
            current fingerprint of the call, in the order of their acceptance,
            the reader's own name followed by "(you)".
        source: What gives the number: the tool, or a rule with its version.
    """

    needed: int
    approvers: list[str]
    source: str


class ArgumentRow(NamedTuple):
    """One argument of a call, as the page shows it.

    Attributes:
        key: The name of the argument, hidden characters shown.
        text: The value of the argument, as ``argument_rows`` shows it.
        is_main: True for the main argument of the tool, decided on the raw
            name, so that two names that look alike are never both marked.
        size: The size of a long value, as ``size_text()`` tells it, or "" for
            a short one (see ``long_values``).
        is_large: True for the main argument that the page draws in large type:
            a main argument of at most ``LARGE_MAIN_CHARACTERS`` characters that
            is not long.
    """

    key: str
    text: str
    is_main: bool
    size: str = ""
    is_large: bool = False

    @property
    def is_long(self) -> bool:
        """Whether the value is a long one."""
        return bool(self.size)


@dataclass(frozen=True)
class DecisionView:
    """The content of the decision view of one call.

    It holds plain values only, so that any page can render it with the
    ``reststroke/decision_view.html`` partial, in the admin or outside it.

    Attributes:
        sends_data_out: True when the tool of the call has the mark "may send data
            out" as it is now, or when the tool is gone (a tool with no known
            mark counts as marked, as the default of the field does).
        why_it_waits: The text that says why the call waits, or "" (always ""
            for a call that is not pending: its wait is over).
        rule_citation: The pk of the rule that holds the call, as text, or "".
        offers_acceptance: True when the call is pending, so that a person can
            still accept it and the page tells what goes out then.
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
        argument_rows: The key, the text and the mark of the main argument of
            each top-level argument, the main argument first, then the keys in
            sorted order (see ``argument_rows``).
        arguments: The arguments of the call as indented JSON.
        earlier_calls: The calls of the same session that arrived before this
            call, oldest first, at most ``EARLIER_CALLS_SHOWN`` of them (the
            latest ones).
        more_earlier_calls: True when older calls of the session exist.
        agent_purpose: The purpose that an administrator wrote for the agent,
            or "".
        agent_contact: The name of the contact group of the agent, or "".
        tool_what_to_check: The text "what to check" of the tool of the call,
            written by an administrator, or "" when none is written or the tool
            was removed.
        tool_what_it_does: The sentence that an administrator wrote for the tool
            of the call, or "" when none is written or the tool was removed.
        kind_what_to_check: The text "what to check" of the kind of the call
            (``Call.kind``, fixed at arrival), or "" when none is written or the
            call has no kind.
        agent_tools: The tool list of the agent, as ``server/name``, in sorted
            order.
        tool_outside_list: True when the tool of the call is not in the tool
            list of the agent, as it is now. False when the tool was removed:
            nothing remains to compare.
        tool_removed: True when the tool of the call was removed.
        deciding_groups: The names of the groups whose ``DecisionRight`` on the
            tool covers the level of the call (``covering_rights()``), in sorted
            order; empty when the tool was removed or no right covers it.
        level_text: The sensitivity level of the call that the check of the
            decision uses (``requirements_now()``), with the rule and version
            that gave it when the level is above 0 (see ``level_text()``).
        earlier_refusals: The time and the reason of each earlier refusal of a
            call to the same tool in the same session, newest first. The
            reason is the label of the code that the agent got with "no", and
            the details of a person, which the agent did not get.
        approvals: The approvals of a pending call that needs more than one
            (``approval_state()``), else None (the page then shows nothing
            about approvals).
        content_emptied: True when the command ``empty_content`` emptied the
            content of the call: the empty texts and arguments were not
            sent empty, and the page says so.
        later_calls: The calls of the same session that arrived after this
            call, oldest first, at most ``EARLIER_CALLS_SHOWN`` of them (the
            first ones).
        more_later_calls: True when later calls of the session exist that the
            list does not show.

    Each text has its hidden characters shown as visible escapes, and keeps its
    line feeds.
    """

    sends_data_out: bool
    why_it_waits: str
    rule_citation: str
    offers_acceptance: bool
    above_rights: str
    identity_rows: list[tuple[str, str]]
    rows: list[tuple[str, str]]
    requester_message: str
    call_name: str
    agent_rows: list[tuple[str, str]]
    argument_rows: list[ArgumentRow]
    arguments: str
    earlier_calls: list[EarlierCall]
    more_earlier_calls: bool
    agent_purpose: str
    agent_contact: str
    tool_what_to_check: str
    tool_what_it_does: str
    kind_what_to_check: str
    agent_tools: list[str]
    tool_outside_list: bool
    tool_removed: bool
    deciding_groups: list[str]
    level_text: str
    earlier_refusals: list[tuple[str, str]]
    approvals: ApprovalState | None
    content_emptied: bool
    later_calls: list[EarlierCall]
    more_later_calls: bool

    @property
    def main_row(self) -> ArgumentRow | None:
        """The row of the main argument, or None when the call has none."""
        return next((row for row in self.argument_rows if row.is_main), None)

    @property
    def short_rows(self) -> list[ArgumentRow]:
        """The rows that are neither the main argument nor long, in their order."""
        return [
            row for row in self.argument_rows if not row.is_main and not row.is_long
        ]

    @property
    def long_rows(self) -> list[ArgumentRow]:
        """The long rows in their order: the main argument first when it is long."""
        return [row for row in self.argument_rows if row.is_long]

    @property
    def has_long_value(self) -> bool:
        """Whether a value of the call is long, so the page reminds before the decision."""
        return bool(self.long_rows)

    @property
    def session_count(self) -> int:
        """The number of other calls of the session that the page shows."""
        return len(self.earlier_calls) + len(self.later_calls)

    @property
    def session_opens(self) -> bool:
        """Whether the session shows open: the tool may send data out, or a call of it was refused."""
        return self.sends_data_out or any(
            call.refused for call in (*self.earlier_calls, *self.later_calls)
        )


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


def time_text(moment: datetime | None) -> str:
    """Return the time in the current time zone and the active language."""
    if moment is None:
        return ""
    return formats.date_format(timezone.localtime(moment), "DATETIME_FORMAT")


def hour_text(moment: datetime, near: datetime) -> str:
    """Return the hour of a moment, with its date when it is not the day of ``near``."""
    local = timezone.localtime(moment)
    if local.date() == timezone.localtime(near).date():
        return formats.time_format(local, "TIME_FORMAT")
    return time_text(moment)


def sends_data_out_mark(call: Call) -> bool:
    """Return whether the call shows the mark "may send data out".

    It is the mark of the tool as it is now. A call whose tool is gone counts as
    marked, as the default of the field does.
    """
    return call.tool is None or call.tool.sends_data_out


def above_rights_mark(call: Call) -> str:
    """Return the mark of a call above the rights of its requester, or "" within them."""
    if call.rights_class == Call.RightsClass.ABOVE:
        return str(Call.RightsClass.ABOVE.label)
    return ""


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
        ("deadline", time_text(call.deadline)),
    )
    return [
        (Call._meta.get_field(name).verbose_name, _shown(text)) for name, text in values
    ]


def _names_in_order(arguments: dict | None, main_argument: str) -> list[str]:
    """Return the names of the arguments, the main one first, the others sorted."""
    return sorted(arguments or (), key=lambda name: (name != main_argument, name))


def argument_names(call: Call) -> list[str]:
    """Return the names of the arguments of a call, in the order of its page.

    The names are the stored ones: show them through ``show_hidden()``.
    """
    return _names_in_order(call.arguments, _main_argument(call))


def argument_rows(arguments: dict | None, main_argument: str = "") -> list[ArgumentRow]:
    """Return the key and the text of each top-level argument, keys sorted.

    The main argument comes first when the call has it, and only that row is
    marked ``is_main``. With no main argument (``""``), no row is.

    A string shows as text (an empty string as ``""``), any other value as
    compact JSON. Each key and each value has its hidden characters shown as
    visible escapes. The whole value stays: nothing is cut.

    Args:
        arguments: The arguments of a call. The field allows null.
        main_argument: The main argument of the tool, or "".

    Returns:
        One row for each key, or an empty list for no argument.
    """
    if not arguments:
        return []
    rows = []
    for key in _names_in_order(arguments, main_argument):
        text = _shown(_argument_text(arguments[key]))
        is_main = bool(main_argument) and key == main_argument
        rows.append(
            ArgumentRow(
                _shown(key),
                text,
                is_main,
                size_text(text),
                is_main and not is_long(text) and len(text) <= LARGE_MAIN_CHARACTERS,
            )
        )
    return rows


def _argument_text(value: object) -> str:
    """Return one argument value as text, its hidden characters not yet shown."""
    if value == "":
        return '""'
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _main_argument(call: Call) -> str:
    """Return the name of the main argument of the tool of the call, or ""."""
    return call.tool.main_argument_in_force if call.tool else ""


class ListedValue(NamedTuple):
    """An argument of a call, as a row of a list shows it.

    Attributes:
        key: The name of the argument, hidden characters shown.
        text: The value, cut when it is long (``short_text()``).
        size: The size of a value that is cut, else "".
    """

    key: str
    text: str
    size: str


def listed_value(call: Call) -> ListedValue | None:
    """Return the main argument of a call for a list, or None when it has none.

    The value has the text that ``argument_rows()`` gives to the page of the call.

    Args:
        call: The call, with its ``tool`` readable.
    """
    name = _main_argument(call)
    if not name or name not in (call.arguments or {}):
        return None
    return _listed_argument(call, name)


def listed_target(call: Call) -> ListedValue | None:
    """Return the first target argument of a call that is not its main argument.

    The first one is the first in the declaration of the tool. None when the call has
    no other target, for a tool that is gone, and for a broken declaration.

    Args:
        call: The call, with its ``tool`` readable.
    """
    if call.tool is None or declaration_errors(call.tool.arguments):
        return None
    main_argument = _main_argument(call)
    for name in target_arguments(call.tool.arguments, call.arguments or {}):
        if name != main_argument:
            return _listed_argument(call, name)
    return None


def _listed_argument(call: Call, name: str) -> ListedValue:
    return ListedValue(
        show_hidden(name), *short_text(_argument_text(call.arguments[name]))
    )


def _agent_rows(call: Call) -> list[tuple[str, str]]:
    """Return the label and the text of each field that the agent wrote."""
    if call.content_emptied_at:
        no_evidence = EMPTIED_TEXT
    else:
        no_evidence = _("The agent quotes no text.")
    return [
        (_("justification"), _shown(call.justification)),
        (
            _("text that the agent quotes (not verified)"),
            _shown(call.evidence) or no_evidence,
        ),
    ]


def _identity_rows(call: Call) -> list[tuple[str, str]]:
    """Return the label and the text that place the call on a decision page.

    They name the call and say its kind of work. The fingerprint does not cover
    them: they tell two calls apart or say where the call belongs.
    """
    return [
        (_("number"), str(call.pk)),
        (Call._meta.get_field("agent").verbose_name, show_hidden(call.agent.name)),
        (
            Call._meta.get_field("session").verbose_name,
            _shown(call.session.reference),
        ),
        (
            Call._meta.get_field("origin_reference").verbose_name,
            _shown(call.origin_reference),
        ),
        (
            Call._meta.get_field("kind").verbose_name,
            _shown(call.kind.name) if call.kind else _("No kind"),
        ),
    ]


def _earlier_refusals(call: Call, reader: AbstractUser) -> list[tuple[str, str]]:
    """Return the time and the reason of each earlier refusal, newest first.

    They are the refused calls of the same session to the same server name and
    tool name that arrived before the call: an earlier ``created_at``, or the
    same one and a lower pk. An expired call, or an arrival that was refused
    before it was stored, is not among them. A refusal of a call that the reader
    may not see in detail (``call_visibility``) is left out, as the section of
    the earlier calls hides that call. The sort key is the time of the refusal
    that the page shows, then the pk of the call, newest first. The reason comes
    from ``page_reason()``: the code that the gate gets (``refusals_of()``) as its
    label, and the details that a person wrote with it, for a reader who may open
    the refused call (``call_access()``). A refusal with no audit entry left has no
    time and no reason, so it is left out. It runs three queries, then what
    ``call_visibility()`` and ``call_access()`` read once, then one query for the
    lists of the agents when a refusal has a code about a person, and one more for
    the lists of the persons who accepted when a refusal has
    ``no_right_to_decide``, whatever the number of refusals.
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
    can_see = call_visibility(reader)
    visible = [earlier for earlier in calls if can_see(earlier)]
    codes = refusals_of(visible)
    access = call_access(reader, visible)
    refusals = sorted(
        ((*codes[earlier.pk], earlier) for earlier in visible if earlier.pk in codes),
        key=lambda refusal: (refusal[1], refusal[2].pk),
        reverse=True,
    )
    return [
        (
            time_text(moment),
            page_reason(
                closing_decision(earlier),
                code,
                earlier.content_emptied_at is not None,
                may_open=access[earlier.pk] is not None,
            ),
        )
        for code, moment, earlier in refusals
    ]


_CLOSING_OUTCOME = {
    CallStatus.ACCEPTED: Decision.Outcome.ACCEPTED,
    CallStatus.FORWARDED: Decision.Outcome.ACCEPTED,
    CallStatus.REFUSED: Decision.Outcome.REFUSED,
}


def decisions_with_persons() -> Prefetch:
    """Return the prefetch of the decisions of calls, each with who decided.

    With it, ``closing_decision()`` and ``deciders_text()`` make no query.
    """
    return Prefetch("decisions", Decision.objects.select_related("decided_by"))


def closing_decision(call: Call) -> Decision | None:
    """Return the decision that gave the status of the call, or None.

    It is the last decision of the call when its outcome gave the status: an
    acceptance for an accepted or forwarded call, a refusal for a refused call.
    A pending or expired call has none. Nor has a call refused at arrival or
    before the forward, which no rule and no person decided: an accepted call
    that changes waits again and keeps its acceptance, so the last decision of
    such a call can be an acceptance that did not close it.

    Args:
        call: The call, with its ``decisions`` readable.
    """
    decisions = list(call.decisions.all())
    last = decisions[-1] if decisions else None
    if last is not None and last.outcome == _CLOSING_OUTCOME.get(call.status):
        return last
    return None


def outcome_text(call: Call) -> str:
    """Return what the tool did with a forwarded call, as a page says it.

    "" for a call that was not forwarded: only a forwarded call has an outcome.
    The labels are those of ``Call.Outcome``, as the admin shows them. A call
    with no outcome stored reads "Not reported yet", never as a success, because
    any outcome can still come. "Unknown" says that the call may have run or not.
    This is the outcome of the forward, not the decision (``Decision.Outcome``).

    Args:
        call: The call.
    """
    if call.status != CallStatus.FORWARDED:
        return ""
    if not call.outcome:
        return gettext("Not reported yet")
    if call.outcome == Call.Outcome.UNKNOWN:
        return gettext("%(outcome)s (the call may have run or not)") % {
            "outcome": call.get_outcome_display()
        }
    return str(call.get_outcome_display())


def status_text(call: Call) -> str:
    """Return the status of the call, with its outcome after it when it has one.

    For example "Forwarded · Failed". The outcome comes from ``outcome_text()``.

    Args:
        call: The call.
    """
    outcome = outcome_text(call)
    status = str(call.get_status_display())
    return f"{status} · {outcome}" if outcome else status


def deciders_text(call: Call, user: AbstractUser | None) -> str:
    """Return who closed the call, as the pages say it: "" when nobody did.

    It is ``decided_by_text()`` of the closing decision. An accepted or
    forwarded call that a person closed names each person who accepted it with
    the fingerprint of the closing acceptance (``is_approval()`` reads the same
    persons as ``approval_filter()``), in the order of their acceptance, apart
    by commas: one name for a call that needed one approval. It does not read
    the number of approvals, which a superuser can lower after the call closed.

    Args:
        call: The call, with its ``decisions`` and their ``decided_by``
            readable.
        user: The reader, whose own name is followed by "(you)"; None for the
            plain user name.
    """
    closing = closing_decision(call)
    if closing is None:
        return ""
    if (
        closing.outcome == Decision.Outcome.ACCEPTED
        and closing.decided_by_id is not None
    ):
        return ", ".join(decider_names(call, closing, user))
    return decided_by_text(closing, user)


def decider_names(
    call: Call, decision: Decision, user: AbstractUser | None
) -> list[str]:
    """Return the name of each person behind a decision that a person made.

    A refusal has one. An acceptance has each person who accepted the call with the
    same fingerprint, in the order of their acceptance.

    Args:
        call: The call, with its ``decisions`` and their ``decided_by`` readable.
        decision: The decision of a person that gave the call its status.
        user: The reader, whose own name is followed by "(you)"; None for the
            plain user name.
    """
    if decision.outcome == Decision.Outcome.REFUSED:
        return [decided_by_text(decision, user)]
    return _approver_names(call.decisions.all(), decision.fingerprint, user)


def rule_text(rule: str, version: int | None) -> str:
    """Return the rule as a page names it: "rule N, version V", or "rule N".

    Args:
        rule: The rule number, as it shows.
        version: The version stored with the decision; None when none is stored.
    """
    if version is None:
        return gettext("rule %(rule)s") % {"rule": rule}
    return gettext("rule %(rule)s, version %(version)s") % {
        "rule": rule,
        "version": version,
    }


def decided_by_text(decision: Decision, user: AbstractUser | None) -> str:
    """Return who made the decision: the user name, or the rule with its version.

    A rule shows as "rule N, version V" with the version stored on the
    decision, or "rule N" when the decision stores none.

    Args:
        decision: The decision, with ``decided_by`` readable.
        user: The reader, whose own name is followed by "(you)"; None for the
            plain user name.
    """
    if decision.decided_by_id is None:
        return rule_text(decision.rule, decision.rule_version)
    name = show_hidden(decision.decided_by.get_username())
    if user is not None and decision.decided_by_id == user.pk:
        return gettext("%(name)s (you)") % {"name": name}
    return name


def _agent_tools(call: Call) -> tuple[list[str], bool]:
    """Return the tool list of the agent, and whether the tool is outside it.

    The list is read now, because it may change while the call waits. The names
    come from the tool servers, so each shows its hidden characters. The flag is
    False when the tool was removed.
    """
    rights = AgentToolRight.objects.filter(agent=call.agent_id).select_related("tool")
    tools = [right.tool for right in rights]
    names = sorted(f"{tool.server}/{tool.name}" for tool in tools)
    outside = call.tool_id is not None and all(
        tool.pk != call.tool_id for tool in tools
    )
    return [_shown(name) for name in names], outside


def call_sentence(call: Call) -> str:
    """Return what the call does, for a list of calls: the sentence of its tool.

    An administrator wrote the sentence. Without one, or when the tool was removed, it
    is the server and the name of the tool.

    Args:
        call: The call, with its ``tool`` readable.
    """
    if call.tool and call.tool.what_it_does:
        return _shown(call.tool.what_it_does).removesuffix(".")
    return f"{_shown(call.server_name)}/{_shown(call.tool_name)}"


def level_text(level: int, rule: str, version: int | None) -> str:
    """Return the level, with "(rule N, version V)" after it when a rule gave it.

    Args:
        level: The sensitivity level.
        rule: The number of the rule that gave it, "" when none is known.
        version: The version of that rule, or None.
    """
    if not rule:
        return str(level)
    return gettext("%(level)s (%(rule)s)") % {
        "level": level,
        "rule": rule_text(rule, version),
    }


def approvals_source_text(source: RuleSource | None) -> str:
    """Return what set a number of approvals: its rule with version, or the tool.

    Args:
        source: The rule that set the number, ``None`` when the tool did.
    """
    return gettext("the tool") if source is None else rule_text(*source)


def approvals_text(number: int, source: RuleSource | None) -> str:
    """Return a number of approvals with what set it, as "2 (rule 5, version 1)".

    Args:
        number: The number of approvals.
        source: The rule that set it, ``None`` when the tool did.
    """
    return gettext("%(number)s (%(source)s)") % {
        "number": number,
        "source": approvals_source_text(source),
    }


def requirements_level_text(requirements: Requirements) -> str:
    """Return the level of the requirements, with the rule that gave it.

    The one place that writes the level that a check uses now: the decision
    page and the admin page of a waiting call both call it, so they name the
    same level and the same source.

    Args:
        requirements: What the call needs now (``requirements_now()``).
    """
    return level_text(requirements.level, *(requirements.level_source or ("", None)))


def _deciding_groups(call: Call, rules: Sequence[Rule]) -> list[str]:
    """Return the groups that may decide the call at its level now, in order."""
    if call.tool_id is None:
        return []
    names = covering_rights(call, rules).values_list("group__name", flat=True)
    return [_shown(name) for name in sorted(names)]


def _session_calls(
    call: Call, reader: AbstractUser, *, later: bool
) -> tuple[list[EarlierCall], bool]:
    """Return the calls of the session that arrived before the call, or after it.

    Before the call means an earlier ``created_at``, or the same one and a
    lower pk; after it, a later one. Both come oldest first. At most
    ``EARLIER_CALLS_SHOWN`` are returned, the ones nearest to the call, and the
    flag tells whether more exist (the query asks for one more). The queries do
    not grow with the number of calls or of their tools: the calls with their
    tool and requester, then their decisions with the person who decided, then
    what ``call_visibility`` reads once.
    """
    if later:
        near = Q(created_at__gt=call.created_at) | Q(
            created_at=call.created_at, pk__gt=call.pk
        )
        order = ("created_at", "pk")
    else:
        near = Q(created_at__lt=call.created_at) | Q(
            created_at=call.created_at, pk__lt=call.pk
        )
        order = ("-created_at", "-pk")
    found = list(
        Call.objects.filter(session=call.session_id)
        .filter(near)
        .select_related("tool", "requester")
        .prefetch_related(decisions_with_persons())
        .order_by(*order)[: EARLIER_CALLS_SHOWN + 1]
    )
    more = len(found) > EARLIER_CALLS_SHOWN
    shown = found[:EARLIER_CALLS_SHOWN]
    if not later:
        shown.reverse()
    can_see = call_visibility(reader)
    rows = []
    for other in shown:
        if not can_see(other):
            rows.append(EarlierCall(visible=False))
            continue
        rows.append(
            EarlierCall(
                visible=True,
                time=time_text(other.created_at),
                name=f"{_shown(other.server_name)}/{_shown(other.tool_name)}",
                status=status_text(other),
                decided_by=deciders_text(other, reader),
                requester=(
                    ""
                    if other.requester_id == call.requester_id
                    else _shown(other.requester.get_username())
                ),
                refused=other.status == CallStatus.REFUSED,
                hour=hour_text(other.created_at, call.created_at),
                sentence=call_sentence(other),
            )
        )
    return rows, more


def _approver_names(
    decisions: Iterable[Decision], fingerprint: str, user: AbstractUser | None
) -> list[str]:
    """Return the name of each person whose acceptance counts, in their order."""
    persons = {
        decision.decided_by_id: decision
        for decision in decisions
        if is_approval(decision, fingerprint)
    }
    return [decided_by_text(decision, user) for decision in persons.values()]


def approval_state(
    call: Call, reader: AbstractUser, requirements: Requirements
) -> ApprovalState | None:
    """Return what a page says of the approvals of a call: number, source, persons.

    Only a pending call that needs more than one approval has something to
    say: for any other call the result is None. It makes no query for a call whose
    decisions are already loaded (``decisions_with_persons()``).

    Args:
        call: The call.
        reader: The person who reads the page, whose own name is followed by
            "(you)".
        requirements: What the call needs now (``requirements_now()``), which
            the decision checks too.
    """
    if call.status != CallStatus.PENDING or requirements.approvals < 2:
        return None
    prefetch_related_objects([call], decisions_with_persons())
    source = requirements.approvals_source
    return ApprovalState(
        needed=requirements.approvals,
        approvers=_approver_names(
            call.decisions.all(), call.compute_fingerprint(), reader
        ),
        source=approvals_source_text(source),
    )


def approvals_missing(approvals: ApprovalState | None) -> int:
    """Return how many acceptances a waiting call still needs: at least one.

    A call waits for one more also when its number of approvals was lowered after an
    acceptance: a lower number closes no call.

    Args:
        approvals: The approvals of the call (``approval_state()``).
    """
    if approvals is None:
        return 1
    return max(approvals.needed - len(approvals.approvers), 1)


def approval_lines(approvals: ApprovalState) -> list[str]:
    """Return the sentences on the approvals of a call: count, source, then names.

    With no acceptance, there is no sentence on names.
    """
    count = {"done": len(approvals.approvers), "needed": approvals.needed}
    lines = [
        gettext("Approvals: %(done)s of %(needed)s") % count,
        gettext("Number set by: %(source)s") % {"source": approvals.source},
    ]
    if approvals.approvers:
        names = ", ".join(approvals.approvers)
        lines.append(gettext("Accepted by: %(names)s") % {"names": names})
    return lines


def build_decision_view(call: Call, reader: AbstractUser) -> DecisionView:
    """Return the content of the decision view of a call.

    Args:
        call: The call to show.
        reader: The person who reads the page, for the earlier calls that they
            may see and the "(you)" after their name. It has no default value,
            so that a caller that forgets it fails at once.
    """
    earlier_calls, more_earlier_calls = _session_calls(call, reader, later=False)
    later_calls, more_later_calls = _session_calls(call, reader, later=True)
    pending = call.status == CallStatus.PENDING
    agent_tools, tool_outside_list = _agent_tools(call)
    contact = call.agent.contact
    entry = _waiting_entry(call) if pending else None
    # One read of the rules, so that the level, the groups and the approvals of
    # the page are those that the check of a decision uses.
    rules = rules_in_force([call.tool_id])[call.tool_id]
    requirements = requirements_now(call, rules)
    return DecisionView(
        sends_data_out=sends_data_out_mark(call),
        why_it_waits=_why_it_waits(entry),
        rule_citation=entry.rule if entry else "",
        offers_acceptance=pending,
        above_rights=above_rights_mark(call),
        identity_rows=_identity_rows(call),
        rows=_fingerprint_rows(call),
        requester_message=_shown(call.requester_message),
        call_name=f"{_shown(call.server_name)}/{_shown(call.tool_name)}",
        agent_rows=_agent_rows(call),
        argument_rows=argument_rows(call.arguments, _main_argument(call)),
        arguments=_shown(
            json.dumps(call.arguments, ensure_ascii=False, indent=2, sort_keys=True)
        ),
        earlier_calls=earlier_calls,
        more_earlier_calls=more_earlier_calls,
        agent_purpose=_shown(call.agent.purpose),
        agent_contact=_shown(contact.name) if contact else "",
        tool_what_to_check=_shown(call.tool.what_to_check) if call.tool else "",
        tool_what_it_does=_shown(call.tool.what_it_does) if call.tool else "",
        kind_what_to_check=_shown(call.kind.what_to_check) if call.kind else "",
        agent_tools=agent_tools,
        tool_outside_list=tool_outside_list,
        tool_removed=call.tool_id is None,
        deciding_groups=_deciding_groups(call, rules),
        level_text=requirements_level_text(requirements),
        earlier_refusals=_earlier_refusals(call, reader),
        approvals=approval_state(call, reader, requirements),
        content_emptied=call.content_emptied_at is not None,
        later_calls=later_calls,
        more_later_calls=more_later_calls,
    )
