"""What a page says after a click on a decision, and the call that the inbox opens next."""

from collections.abc import Iterable

from django.contrib.auth.models import AbstractUser
from django.utils.html import format_html
from django.utils.safestring import SafeString
from django.utils.translation import gettext, ngettext

from reststroke.calls.decisions import (
    ALREADY_APPROVED,
    ALREADY_DECIDED,
    approvers_of,
)
from reststroke.models import Call, Decision, Rule
from reststroke.pages.call_sort import expiry_order, most_urgent
from reststroke.pages.chosen_kind import inbox_url
from reststroke.pages.decision_view import (
    approval_state,
    approvals_missing,
    closing_decision,
)
from reststroke.rules.in_force import requirements_now
from reststroke.rules.personal import personal_rule_on
from reststroke.statuses import CallStatus

# In the address of a page that opens by itself after a decision or after "Skip".
# There, the buttons do not answer at once (``pages.css``, ``reststroke-guarded``).
GUARDED = "guarded"


def call_after(call: Call, decidable: Iterable[Call]) -> Call | None:
    """Return the call that expires just after this one, or None.

    The order is the one of the list (``expiry_order()``). A call that expires before
    this one is not returned: from call to call, a person reaches the end and does not
    turn in a circle. Nor is a call whose deadline has passed (``most_urgent()``).

    Args:
        call: The call that the person decided, reads or skips.
        decidable: The calls that the person may decide (``decidable_calls()``), of
            the kind that they chose (``of_kind()``).
    """
    here = expiry_order(call)
    return most_urgent(other for other in decidable if expiry_order(other) > here)


def guarded_url(call: Call, kind: str) -> str:
    """Return the address of the decision page of a call that opens by itself.

    Args:
        call: The call.
        kind: The kind that the person chose (``chosen_kind()``).
    """
    return inbox_url("decision", call, kind=kind, **{GUARDED: 1})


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


def done_message(call: Call, user: AbstractUser, outcome: str, kind: str) -> SafeString:
    """Return ``done_text()`` with a link to the call, for a page of another call.

    Args:
        call: The call, as the decision left it.
        user: The person who decided.
        outcome: ``ACCEPTED`` or ``REFUSED``.
        kind: The kind that the person chose (``chosen_kind()``).
    """
    return format_html(
        '{} <a href="{}">{}</a>',
        done_text(call, user, outcome),
        inbox_url("decision", call, kind=kind),
        gettext("See it again"),
    )
