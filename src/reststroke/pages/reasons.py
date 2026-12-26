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

from reststroke.calls.arrivals import (
    ARGUMENTS_TOO_DEEP,
    DAILY_LIMIT_REACHED,
    INACTIVE_REQUESTER,
    REQUESTER_NOT_ALLOWED,
)
from reststroke.calls.decisions import (
    ALREADY_APPROVED,
    ALREADY_DECIDED,
    APPROVAL_RECORDED,
    FINGERPRINT_MISMATCH,
    REFUSED_BY_PERSON,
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
from reststroke.utils.characters import show_lines
from reststroke.utils.codes import AGENT_DISABLED, AGENT_KEY_ENDED, DEADLINE_PASSED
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

REASON_LABELS = {
    REFUSED_BY_RULE: _("Refused by a rule"),
    REFUSED_BY_PERSON: _("Refused by a person"),
    RULE_EVALUATION_FAILED: _("A rule could not compare its argument"),
    SENDS_DATA_OUT: _("The tool sends data out"),
    TOOL_TO_REVIEW: _("No person reviewed the current definition of the tool"),
    SEVERAL_APPROVALS: _("The call needs the approval of several persons"),
    DAILY_BUDGET_USED_UP: _("The daily budget of a rule is used up"),
    OBSERVED_ACCEPT: _("A rule in observation would have accepted the call"),
    OBSERVED_REFUSE: _("A rule in observation would have refused the call"),
    OBSERVED_ACCEPT_WAITS: _(
        'An "accept" rule in observation matched, but the call would have waited for a person'
    ),
    OBSERVED_ASK: _("A rule in observation would have asked a person"),
    OBSERVED_FAILED: _("A rule in observation could not compare its argument"),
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
    TARGET_NOT_VISIBLE: _("The target exists and the requester cannot see it"),
    TARGET_NOT_FOUND: _("The target does not exist"),
    TARGET_NOT_DECLARED: _("The host did not say who can see the target of the tool"),
    TARGET_CHANGED: _("The target changed since the call arrived"),
    ABOVE_RIGHTS: _("The requester has no right to make calls to the tool"),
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
        "The person signed in a way that the host does not allow"
    ),
    ALREADY_DECIDED: _("The call was already decided"),
    ALREADY_APPROVED: _("The person already accepted the call"),
    APPROVAL_RECORDED: _("An acceptance before the last one: the call keeps waiting"),
    FINGERPRINT_MISMATCH: _("The call changed since it was read or accepted"),
    DEADLINE_PASSED: _("The deadline of the call has passed"),
    TOOL_REMOVED: _("The tool of the call was removed"),
    DECLARATION_CHANGED: _(
        "The arguments of the call no longer match the declaration of the tool"
    ),
    REQUESTER_RIGHT_LOST: _("The requester lost the right to make calls to the tool"),
    OUTCOME_SUCCEEDED: _("Outcome reported by the gate: succeeded"),
    OUTCOME_FAILED: _("Outcome reported by the gate: failed"),
    OUTCOME_UNKNOWN: _("No outcome reported within the delay: unknown"),
    SUPERUSER_ONLY_CALL_RIGHT: _(
        "Only the superuser status gave the requester the right to make calls to "
        "the tool"
    ),
    CALL_RIGHT_FROM_DECISION_RIGHT: _(
        "The requester had the right to make calls to the tool only from the right "
        "to decide them"
    ),
    SUPERUSER_ONLY_DECISION: _(
        "Only the superuser status gave the person who decided the right to decide "
        "the call"
    ),
    SUPERUSER_ONLY_TARGET: _(
        "Only the superuser status let the requester see the targets of the call"
    ),
}


def reason_label(code: str) -> str:
    """Return the label of the code in the active language, or the code itself."""
    label = REASON_LABELS.get(code)
    return code if label is None else str(label)


def is_rule_reason(decision: Decision | None) -> bool:
    """Say whether the reason of the decision is a code, not the words of a person.

    A rule writes a code (``refused_by_rule``), and so does a refusal that no
    decision made (at arrival or before the forward): ``decision`` is None then.
    A person writes their own words, also when they type a text that equals a
    code.
    """
    return decision is None or decision.decided_by_id is None


def shown_reason(decision: Decision | None, text: str, emptied: bool) -> str:
    """Return the reason as a page shows it.

    Args:
        decision: The decision that gave the reason, or None.
        text: The stored reason: the words of a person or a code.
        emptied: True when the command ``empty_content`` emptied the call. It
            empties the words of a person and keeps a code.

    Returns:
        The label of a code (a code with no label as is), the words of a person
        as written, or the emptied text for words that were emptied.
    """
    if is_rule_reason(decision):
        return reason_label(text)
    if not text and emptied:
        return str(EMPTIED_TEXT)
    return text


def page_reason(decision: Decision | None, text: str, emptied: bool) -> str:
    """Return the reason as a page shows it (the inbox and the admin page of a call), in lines.

    Each stored text goes through the display of the hidden characters. A
    label and the emptied text do not: they come from the catalog, and its
    French texts hold no-break spaces, which this display would turn into a
    visible escape.

    Args:
        decision: The decision that gave the reason, or None.
        text: The stored reason: the words of a person or a code.
        emptied: True when the command ``empty_content`` emptied the call.

    Returns:
        What ``shown_reason()`` gives, with each hidden character of a stored
        text shown as a visible escape and the line feeds kept.
    """
    if (is_rule_reason(decision) and text in REASON_LABELS) or (not text and emptied):
        return shown_reason(decision, text, emptied)
    return "\n".join(show_lines(text))
