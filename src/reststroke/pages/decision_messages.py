"""The texts that tell a person why a decision was refused or what it did.

The decision view of the admin and the decision page of the inbox show the
same texts, so they live here.
"""

from django.utils.translation import gettext_lazy as _

from reststroke.calls.decisions import (
    ALREADY_APPROVED,
    ALREADY_DECIDED,
    FINGERPRINT_MISMATCH,
    DecisionRefused,
)
from reststroke.models import Call, Decision, Rule
from reststroke.rights import (
    NO_RIGHT_TO_DECIDE,
    OWN_CALL_ABOVE_RIGHTS,
    OWN_CALL_RESERVED,
)
from reststroke.sign_in_ways import SIGN_IN_WAY_NOT_ALLOWED
from reststroke.statuses import CallStatus
from reststroke.utils.codes import DEADLINE_PASSED

DECISION_MESSAGES = {
    NO_RIGHT_TO_DECIDE: _(
        "You cannot decide this call: you need a right that covers its tool and "
        "its sensitivity level."
    ),
    OWN_CALL_RESERVED: _(
        "The tool of this call reserves the decision of one's own call: "
        "another person must decide it."
    ),
    OWN_CALL_ABOVE_RIGHTS: _(
        "This call arrived above the rights of its requester: "
        "another person must decide it."
    ),
    SIGN_IN_WAY_NOT_ALLOWED: _(
        "You signed in a way that this installation does not allow to decide "
        "calls. Sign in again with the way that your organisation gives for "
        "decisions, then decide again."
    ),
    ALREADY_APPROVED: _(
        "You already accepted this call: it waits for the acceptance of other persons."
    ),
    ALREADY_DECIDED: _("This call does not wait for a decision any more."),
    FINGERPRINT_MISMATCH: _(
        "This call changed since it arrived: it cannot be accepted, only refused. "
        "Read it again before you refuse it."
    ),
    DEADLINE_PASSED: _(
        "The deadline of this call has passed: it cannot be accepted, only refused."
    ),
}
NO_FINGERPRINT_MESSAGE = _(
    "The decision came without the fingerprint of the call. Open the call "
    "again, then accept it or refuse it."
)
PERSONAL_RULE_MADE = _(
    "The personal rule is made. It waits for a second person to activate it: "
    "until then your calls to this tool wait for a decision."
)
PERSONAL_RULE_IN_FORCE = _(
    "You already have a personal rule on this tool: {state}. The box changed nothing."
)
DECISION_DONE = {
    Decision.Outcome.ACCEPTED: _("The call is accepted."),
    Decision.Outcome.REFUSED: _("The call is refused."),
}
APPROVAL_RECORDED_MESSAGE = _(
    "Your acceptance is recorded. The call waits for the acceptance of other persons."
)


def decision_done_message(decision: Decision) -> str:
    """Return the text that tells what a decision did to its call.

    An acceptance before the last one leaves the call waiting, and says so.
    """
    call = decision.call
    if (
        decision.outcome == Decision.Outcome.ACCEPTED
        and call.status == CallStatus.PENDING
    ):
        return str(APPROVAL_RECORDED_MESSAGE)
    return str(DECISION_DONE[decision.outcome])


def personal_rule_message(rule: Rule) -> str:
    """Return the text that tells what the box "Do not ask me again" did.

    A rule with no text in force is made, or was found waiting: it waits for a
    second person. A rule with a text in force existed already and the box
    changed nothing: the text gives its state of today (``Rule.state``), as the
    page "My rules" does, because a rule that has ended, is not yet in force or
    is in observation decides no call.

    Args:
        rule: The personal rule that ``decide()`` returned, made or found.
    """
    if rule.in_force is None:
        return str(PERSONAL_RULE_MADE)
    return str(PERSONAL_RULE_IN_FORCE).format(state=rule.state)


def refused_too_late(refused: DecisionRefused, outcome: str) -> bool:
    """Return whether a refusal came too late because the content changed.

    The page then comes back with the new content and the typed reason.
    """
    return (
        outcome == Decision.Outcome.REFUSED
        and refused.reason_code == FINGERPRINT_MISMATCH
    )


def fingerprint_was_missing(
    refused: DecisionRefused, call: Call, posted_fingerprint: str
) -> bool:
    """Return whether a refusal for the fingerprint comes from a missing one.

    The call is unchanged and the request carried no fingerprint.
    """
    return (
        refused.reason_code == FINGERPRINT_MISMATCH
        and not posted_fingerprint
        and call.fingerprint == call.compute_fingerprint()
    )
