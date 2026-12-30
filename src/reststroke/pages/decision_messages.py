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
# What the page says to a person who just clicked, when the click decides nothing.
# DECISION_MESSAGES also serves the pages where nobody clicked (the note under
# Accept, the page of a closed call), and those words fit a click less well: they
# do not say that nothing was sent. So these texts are a second set, not a change.
NO_REASON_MESSAGE = _("Nothing is sent: write a reason to refuse.")
CLICK_MESSAGES = {
    ALREADY_DECIDED: _(
        "Your decision is not recorded: this call does not wait for a decision "
        "any more."
    ),
    FINGERPRINT_MISMATCH: _(
        "Nothing is sent: the content changed. Read the call again."
    ),
    DEADLINE_PASSED: _("Nothing is sent: the deadline passed."),
}
NO_FINGERPRINT_MESSAGE = _(
    "The decision came without the fingerprint of the call. Open the call "
    "again, then accept it or refuse it."
)
PERSONAL_RULE_MADE = _(
    "The personal rule is made. It waits for another person to activate it: "
    "until then your calls to this tool wait for a decision."
)
PERSONAL_RULE_IN_FORCE = _(
    "You already have a personal rule on this tool: {state}. The box changed nothing."
)
DECISION_DONE = {
    Decision.Outcome.ACCEPTED: _(
        "The call is accepted. It goes to its tool when the agent comes back for "
        "the answer."
    ),
    Decision.Outcome.REFUSED: _("The call is refused."),
}
APPROVAL_RECORDED_MESSAGE = _(
    "Your acceptance is recorded. The call waits for the acceptance of other persons."
)


def click_message(code: str) -> str:
    """Return the text for a click that ``decide()`` refused with this code.

    The codes that a click can meet and that the page words for a click give
    their text of ``CLICK_MESSAGES``; any other gives its ``DECISION_MESSAGES``
    text.
    """
    return str(CLICK_MESSAGES.get(code) or DECISION_MESSAGES[code])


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
