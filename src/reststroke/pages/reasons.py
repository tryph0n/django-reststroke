"""Readable labels for the reason codes that the admin shows.

A reason code is the stable value that is stored in an audit entry and that a
gate reads (ADR-004). The label is only for the person who reads the admin: it
follows the active language and never replaces the stored code. A code that has
no label shows as itself, so a code that a host or a later change stores never
fails a page.

A change that adds a stored reason code adds its label here, with its French
text in the catalog.
"""

from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from reststroke.calls.arrivals import (
    ARGUMENTS_TOO_DEEP,
    DAILY_LIMIT_REACHED,
    INACTIVE_REQUESTER,
    REQUESTER_NOT_ALLOWED,
)
from reststroke.calls.decisions import (
    AGAINST_POLICY,
    ALREADY_APPROVED,
    ALREADY_DECIDED,
    APPROVAL_RECORDED,
    FINGERPRINT_MISMATCH,
    NOT_REQUESTED,
    OTHER,
    REFUSED_BY_PERSON,
    VALUE_NOT_COPIED,
    WRONG_VALUE,
)
from reststroke.calls.outcomes import (
    OUTCOME_FAILED,
    OUTCOME_SUCCEEDED,
    OUTCOME_UNKNOWN,
)
from reststroke.models import Decision
from reststroke.rights import (
    CALL_RIGHT_FROM_DECISION_RIGHT,
    DECLARATION_CHANGED,
    NO_RIGHT_TO_DECIDE,
    OWN_CALL_ABOVE_RIGHTS,
    OWN_CALL_RESERVED,
    REQUESTER_RIGHT_LOST,
    SUPERUSER_ONLY_CALL_RIGHT,
    SUPERUSER_ONLY_DECISION,
    SUPERUSER_ONLY_TARGET,
    TARGET_CHANGED,
    TARGET_NOT_DECLARED,
    TARGET_NOT_FOUND,
    TARGET_NOT_VISIBLE,
    TOOL_REMOVED,
)
from reststroke.rules.evaluation import (
    ABOVE_RIGHTS,
    AGENT_WITHOUT_RIGHT,
    DAILY_BUDGET_USED_UP,
    OBSERVED_ACCEPT,
    OBSERVED_ACCEPT_WAITS,
    OBSERVED_ASK,
    OBSERVED_FAILED,
    OBSERVED_REFUSE,
    REFUSED_BY_RULE,
    RULE_EVALUATION_FAILED,
    SENDS_DATA_OUT,
    SEVERAL_APPROVALS,
    TOOL_TO_REVIEW,
)
from reststroke.sign_in_ways import SIGN_IN_WAY_NOT_ALLOWED
from reststroke.statuses import AGENT_KEY_CHANGED, REQUESTER_LEFT_LIST
from reststroke.utils.characters import show_hidden, show_text
from reststroke.utils.codes import (
    AGENT_DISABLED,
    AGENT_KEY_ENDED,
    DEADLINE_PASSED,
    NOT_ALLOWED,
)
from reststroke.utils.declaration import (
    CHARACTER_NOT_ALLOWED,
    MISSING_ARGUMENT,
    TEXT_TOO_LONG,
    UNEXPECTED_ARGUMENT,
    UNKNOWN_TYPE,
    UNSTORABLE_CHARACTER,
    WRONG_TYPE,
)

EMPTIED_TEXT = _("Emptied: the content was emptied, it was not sent empty.")
DETAILS_EMPTIED_TEXT = _("Details emptied, if there were any.")
DETAILS_NOT_SHOWN_TEXT = _("Only the persons who can open this call read the details.")

REASON_LABELS = {
    REFUSED_BY_RULE: _("Refused by a rule"),
    REFUSED_BY_PERSON: _("Refused by a person"),
    NOT_REQUESTED: _("This is not what was asked for"),
    WRONG_VALUE: _("A value is wrong"),
    AGAINST_POLICY: _("Asked for, but not allowed here"),
    OTHER: pgettext_lazy("reason for a refusal", "Other"),
    RULE_EVALUATION_FAILED: _("A rule could not compare its argument"),
    SENDS_DATA_OUT: _("The tool may send data out"),
    TOOL_TO_REVIEW: _("No person reviewed the current definition of the tool"),
    SEVERAL_APPROVALS: _("The call needs the approval of several persons"),
    DAILY_BUDGET_USED_UP: _("The daily budget of a rule is used up"),
    OBSERVED_ACCEPT: _("A rule on trial would have accepted the call"),
    OBSERVED_REFUSE: _("A rule on trial would have refused the call"),
    OBSERVED_ACCEPT_WAITS: _(
        'An "accept" rule on trial matched, but the call would have waited for a person'
    ),
    OBSERVED_ASK: _("A rule on trial would have asked a person"),
    OBSERVED_FAILED: _("A rule on trial could not compare its argument"),
    MISSING_ARGUMENT: _("A required argument is missing"),
    UNEXPECTED_ARGUMENT: _("An argument is not declared by the tool"),
    WRONG_TYPE: _("An argument is not of its declared type"),
    UNKNOWN_TYPE: _("The declaration of the arguments of the tool is broken"),
    TEXT_TOO_LONG: _("A text argument is longer than the tool allows"),
    CHARACTER_NOT_ALLOWED: _(
        "A text argument has an invisible, control or direction-changing character "
        "that the tool does not allow"
    ),
    UNSTORABLE_CHARACTER: _(
        "The call has U+0000 or a surrogate code point, which cannot be stored"
    ),
    ARGUMENTS_TOO_DEEP: _("The arguments are nested too deep"),
    INACTIVE_REQUESTER: _("The requester is an inactive user"),
    TARGET_NOT_VISIBLE: _("The target record exists and the requester cannot see it"),
    TARGET_NOT_FOUND: _("The target record does not exist"),
    TARGET_NOT_DECLARED: _(
        "The organization did not say who can see the target records of the tool"
    ),
    TARGET_CHANGED: _("The target record changed since the call arrived"),
    ABOVE_RIGHTS: _("The requester may not use the tool"),
    AGENT_WITHOUT_RIGHT: _("The agent has no right to the tool"),
    AGENT_DISABLED: _("The agent is disabled"),
    AGENT_KEY_CHANGED: _("The agent got a new key"),
    AGENT_KEY_ENDED: _("The key of the agent ended"),
    REQUESTER_NOT_ALLOWED: _("The agent may not act for the requester"),
    REQUESTER_LEFT_LIST: _("The requester left the list of the agent"),
    DAILY_LIMIT_REACHED: _(
        "The requester reached the daily limit of calls above their rights"
    ),
    NO_RIGHT_TO_DECIDE: _(
        "No right to decide the calls to the tool at this sensitivity level"
    ),
    OWN_CALL_RESERVED: _("The decision of one's own call is reserved"),
    OWN_CALL_ABOVE_RIGHTS: _("The call arrived above the rights of its requester"),
    SIGN_IN_WAY_NOT_ALLOWED: _(
        "The person signed in in a way that the organization does not allow"
    ),
    ALREADY_DECIDED: _("The call was already decided"),
    ALREADY_APPROVED: _("The person already accepted the call"),
    APPROVAL_RECORDED: _("An acceptance before the last one: the call keeps waiting"),
    FINGERPRINT_MISMATCH: _("The call changed since it was read or accepted"),
    VALUE_NOT_COPIED: _("The person did not copy the value of the call"),
    DEADLINE_PASSED: _("The deadline of the call has passed"),
    TOOL_REMOVED: _("The tool of the call was removed"),
    DECLARATION_CHANGED: _(
        "The arguments of the call no longer match the declaration of the tool"
    ),
    REQUESTER_RIGHT_LOST: _("The requester lost the right to use the tool"),
    OUTCOME_SUCCEEDED: _("Result reported by the gate: succeeded"),
    OUTCOME_FAILED: _("Result reported by the gate: failed"),
    OUTCOME_UNKNOWN: _("No result reported within the delay: unknown"),
    SUPERUSER_ONLY_CALL_RIGHT: _(
        "Only the superuser status gave the requester the right to use the tool"
    ),
    CALL_RIGHT_FROM_DECISION_RIGHT: _(
        "The requester had the right to use the tool only from the right to "
        "decide its calls"
    ),
    SUPERUSER_ONLY_DECISION: _(
        "Only the superuser status gave the person who decided the right to decide "
        "the call"
    ),
    SUPERUSER_ONLY_TARGET: _(
        "Only the superuser status let the requester see the target records of the call"
    ),
}

# The labels of the codes that the gate gets in place of a stored code. They say no
# more than the code does: ``TARGET_NOT_VISIBLE`` is also the answer for a target
# record that does not exist, while in the audit it means that the record exists.
_GATE_LABELS = {
    TARGET_NOT_VISIBLE: _("The requester cannot see the target record"),
    NOT_ALLOWED: _("Not allowed, see the audit"),
}


def reason_label(code: str) -> str:
    """Return the label of the code in the active language, or the code itself."""
    label = REASON_LABELS.get(code)
    return code if label is None else str(label)


def is_rule_reason(decision: Decision | None) -> bool:
    """Say whether the reason of the decision is a code, not the words of a person.

    A rule writes a code (``refused_by_rule``), and so does a refusal that no
    decision made (at arrival or before the forward): ``decision`` is None then.
    A person writes their own words in ``Decision.reason``, also when they type a
    text that equals a code.
    """
    return decision is None or decision.decided_by_id is None


def person_reason(decision: Decision, emptied: bool) -> str:
    """Return the reason of a refusal by a person as a page shows it, in lines.

    The label of the code comes first, then the details. A refusal stored before
    the codes existed has only its text.

    Args:
        decision: The refusal by a person.
        emptied: True when the command ``empty_content`` emptied the call. It
            empties the details and keeps the code.

    Returns:
        The lines, with each hidden character of the details shown as a visible
        escape. For an emptied call, a text in place of the details says so.
    """
    label = reason_label(decision.reason_code)
    if decision.reason or not emptied:
        # The details are one line and can start with the name of an argument, which
        # the agent chose: a line feed in it must not start a line of its own.
        details = (
            show_hidden(decision.reason)
            if decision.reason_code
            else show_text(decision.reason)
        )
    else:
        details = str(DETAILS_EMPTIED_TEXT if decision.reason_code else EMPTIED_TEXT)
    return "\n".join(part for part in (label, details) if part)


def split_reason(text: str) -> tuple[str, str]:
    """Split a reason as a page shows it into its label and its details.

    Args:
        text: The lines that ``person_reason()`` or ``page_reason()`` gave.
    """
    label, _newline, details = text.partition("\n")
    return label, details


def page_reason(
    decision: Decision | None, code: str, emptied: bool, *, may_open: bool
) -> str:
    """Return the reason of a refusal as a page shows it, in lines.

    The code is the one that the gate got (``refusals_of()``), so the two codes of
    ``_GATE_LABELS`` have a label here that the audit does not use. For a refusal
    by a person, the reason comes from the decision and not from the code: the
    gate never gets the details. A reader who may not open the call gets the
    label of the code and a sentence in place of the details, or of the text of a
    refusal stored before the codes existed. The sentence is there with or without
    details, so that it does not tell whether a person wrote some.

    A code with no label goes through the display of the hidden characters. A
    label does not: it comes from the catalog, and its French texts hold no-break
    spaces, which this display would turn into a visible escape.

    Args:
        decision: The decision that refused the call, or None.
        code: The code that the gate got.
        emptied: True when the command ``empty_content`` emptied the call.
        may_open: Whether the reader may open the call (``call_access()``).
    """
    if not is_rule_reason(decision):
        if may_open:
            return person_reason(decision, emptied)
        label = reason_label(decision.reason_code)
        return "\n".join(part for part in (label, str(DETAILS_NOT_SHOWN_TEXT)) if part)
    if code in _GATE_LABELS:
        return str(_GATE_LABELS[code])
    if code in REASON_LABELS:
        return reason_label(code)
    return show_text(code)
