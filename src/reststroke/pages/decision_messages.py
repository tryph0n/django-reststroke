"""The texts that tell a person what a click on a decision did, or why it did nothing.

The decision pages of the admin and of the inbox show the same texts, so they
live here. ``after_decision`` holds what only the inbox does: it opens the next call.
"""

from django.contrib import messages
from django.contrib.auth.models import AbstractUser
from django.http import HttpRequest
from django.utils.translation import gettext, ngettext
from django.utils.translation import gettext_lazy as _

from reststroke.calls.decisions import (
    ALREADY_APPROVED,
    ALREADY_DECIDED,
    FINGERPRINT_MISMATCH,
    VALUE_NOT_COPIED,
    DecisionRefused,
    approvers_of,
)
from reststroke.models import Call, Decision, Rule
from reststroke.pages.decision_view import (
    approval_state,
    approvals_missing,
    closing_decision,
)
from reststroke.rights import (
    NO_RIGHT_TO_DECIDE,
    OWN_CALL_ABOVE_RIGHTS,
    OWN_CALL_RESERVED,
)
from reststroke.rules.in_force import requirements_now
from reststroke.rules.personal import personal_rule_on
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
CLICK_MESSAGES = {
    ALREADY_DECIDED: _(
        "Your decision is not recorded: this call does not wait for a decision "
        "any more."
    ),
    FINGERPRINT_MISMATCH: _(
        "Nothing is sent: the content changed. Read the call again."
    ),
    DEADLINE_PASSED: _("Nothing is sent: the deadline passed."),
    VALUE_NOT_COPIED: _("Nothing is sent: this is not the value of the call."),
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


def add_message_once(request: HttpRequest, level: int, text: str) -> None:
    """Add a message, unless the same one already waits for the next page.

    A double click sends the form twice and the server answers both with the
    same result sentence. Without this check the page that opens shows it
    twice, and a person reads two events. A message with another level or
    another text is added: it tells something that the first does not.

    Args:
        request: The request that carries the messages.
        level: The level of the message, one of ``django.contrib.messages``.
        text: The text of the message.
    """
    storage = messages.get_messages(request)
    waiting = [(message.level, str(message.message)) for message in storage]
    # Reading marks the messages as shown, which would drop them at the end of
    # the response.
    storage.used = False
    if (level, str(text)) not in waiting:
        messages.add_message(request, level, text)


def click_message(code: str) -> str:
    """Return the text for a click that ``decide()`` refused with this code.

    The codes that a click can meet and that the page words for a click give
    their text of ``CLICK_MESSAGES``; any other gives its ``DECISION_MESSAGES``
    text.
    """
    return str(CLICK_MESSAGES.get(code) or DECISION_MESSAGES[code])


def already_done(
    code: str,
    call: Call,
    user: AbstractUser,
    outcome: str,
    reason_code: str,
    details: str,
    fingerprint: str,
) -> bool:
    """Return whether a refused click repeats a decision that the same person made.

    A second click on one button sends the form twice. The first one decided, so the
    second one is no error. It must carry the same outcome, and the same content for
    an acceptance or the same reason for a refusal: any other click is a new decision,
    which is not recorded.

    Args:
        code: The code of the ``DecisionRefused`` that the click got.
        call: The call, as stored now.
        user: The person who clicked.
        outcome: ``ACCEPTED`` or ``REFUSED``.
        reason_code: The code of the reason that the click sent, "" for an
            acceptance.
        details: The details that the click sent, "" for an acceptance.
        fingerprint: The fingerprint that the click sent.
    """
    if code == ALREADY_APPROVED:
        return True
    closing = closing_decision(call)
    if code != ALREADY_DECIDED or closing is None or closing.outcome != outcome:
        return False
    if outcome == Decision.Outcome.REFUSED:
        return (closing.decided_by_id, closing.reason_code, closing.reason) == (
            user.pk,
            reason_code,
            details,
        )
    return user.pk in approvers_of(call, fingerprint)


def rule_of_first_click(call: Call, user: AbstractUser, asked: bool) -> Rule | None:
    """Return the personal rule to name again after a repeated click, or None.

    The browser drops the answer to a first click when a second one comes, so the
    answer to the second one says all that the first one said.

    Args:
        call: The call that the first click accepted.
        user: The person who clicked.
        asked: Whether the click asked for a personal rule.
    """
    return personal_rule_on(user, call.tool) if asked and call.tool else None


def done_text(call: Call, user: AbstractUser, outcome: str) -> str:
    """Return the sentence on what a decision did.

    An acceptance before the last one says how many are missing.

    Args:
        call: The call, as the decision left it.
        user: The person who decided.
        outcome: ``ACCEPTED`` or ``REFUSED``.
    """
    if outcome == Decision.Outcome.REFUSED:
        return gettext("Call %(n)s refused.") % {"n": call.pk}
    if call.status == CallStatus.PENDING:
        missing = approvals_missing(approval_state(call, user, requirements_now(call)))
        return ngettext(
            "Your acceptance is recorded. The call waits for %(n)s more approval.",
            "Your acceptance is recorded. The call waits for %(n)s more approvals.",
            missing,
        ) % {"n": missing}
    return gettext("Call %(n)s accepted.") % {"n": call.pk}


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
