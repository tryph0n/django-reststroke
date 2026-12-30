"""The refresh of a decision page that a person keeps open.

The script ``reststroke/refresh.js`` asks a state URL again and again while the page
is open. The answer is JSON: the status of the call, plain texts to show, and the
decisions that the page can still offer. Every rule is here, on the server: the
script only puts the texts in their place. The reasons are in ADR-008.
"""

from collections.abc import Mapping
from typing import NamedTuple

from django.contrib.auth.models import AbstractUser
from django.db.models import prefetch_related_objects
from django.http import HttpRequest, JsonResponse
from django.utils.http import urlencode
from django.utils.translation import gettext

from reststroke.calls.decisions import ALREADY_DECIDED, acceptance_blocker
from reststroke.models import Call, Decision
from reststroke.pages.decision_messages import DECISION_MESSAGES
from reststroke.pages.decision_view import (
    ApprovalState,
    DecisionView,
    approval_lines,
    approval_state,
    closing_decision,
    deciders_text,
    decisions_with_persons,
    outcome_line,
    time_text,
)
from reststroke.rules.in_force import requirements_now
from reststroke.statuses import OPEN_STATUSES, CallStatus


class _Changes(NamedTuple):
    """What an open page learns: what changed, and what it can still do."""

    lines: list[str]
    decisions: list[str]
    content_changed: bool


def _approvals_text(approvals: ApprovalState | None) -> str:
    """Return the state of the approvals as a page carries it in its state URL."""
    if approvals is None:
        return ""
    return f"{len(approvals.approvers)}/{approvals.needed}"


def state_url(
    url: str, view: DecisionView, fingerprint: str, *, offers_acceptance: bool
) -> str:
    """Return the URL that an open page asks, with what the page shows now.

    ``refresh_answer()`` compares these values with the call, so that the answer
    tells only what changed since the page loaded.

    Args:
        url: The state URL of the call, with no query.
        view: The decision view that the page shows.
        fingerprint: The fingerprint that the page sends with a decision.
        offers_acceptance: Whether the page has a button that accepts the call.
    """
    shown = {
        "fingerprint": fingerprint,
        "approvals": _approvals_text(view.approvals),
    }
    if offers_acceptance:
        shown["accept"] = "1"
    return f"{url}?{urlencode(shown)}"


def refresh_answer(request: HttpRequest, call: Call) -> JsonResponse:
    """Return the state of the call for a page that shows it. It only reads.

    The caller checks first that the person may open the page of the call.

    The answer never holds the new fingerprint: a page that took it could send a
    decision on a content that the person did not read. A page whose fingerprint is
    not the one of the call now loses its two decisions, because ``decide()`` refuses
    both.

    Args:
        request: The request of a person who may decide the call. Its query holds
            what the page showed (``state_url()``).
        call: The call, as stored now.

    Returns:
        JSON with ``status`` and ``label`` (the status of the call and its text; for
        a call that waits with a new content, the text says so, so that the status
        at the top of the page tells the change), ``notice`` (what changed since the
        page loaded, one sentence or fact on each line, "" for nothing),
        ``decisions`` (the outcomes that the page can still offer),
        ``content_changed`` (True when the page can offer the new content, the
        button "Show the call as it is now") and ``final`` (True when the status of
        the call cannot change any more, so that the page stops asking).
    """
    changes = _changes(call, request.user, request.GET)
    label = call.get_status_display()
    if changes.content_changed:
        label = gettext("%(status)s · content changed") % {"status": label}
    return JsonResponse(
        {
            "status": call.status,
            "label": label,
            "notice": "\n".join(changes.lines),
            "decisions": changes.decisions,
            "content_changed": changes.content_changed,
            "final": call.status not in OPEN_STATUSES,
        }
    )


def _changes(call: Call, reader: AbstractUser, shown: Mapping[str, str]) -> _Changes:
    """Return what changed since the page loaded, and the decisions still possible.

    ``shown`` holds what the page showed (``state_url()``).
    """
    if call.status != CallStatus.PENDING:
        return _Changes(_closing_lines(call, reader), [], content_changed=False)
    fingerprint = call.compute_fingerprint()
    if shown.get("fingerprint") != fingerprint:
        changed = gettext(
            "The content of this call changed after this page loaded. "
            "Read it again before you decide."
        )
        return _Changes([changed], [], content_changed=True)
    lines = []
    decisions: list[str] = [Decision.Outcome.ACCEPTED, Decision.Outcome.REFUSED]
    blocker = acceptance_blocker(call, reader, fingerprint)
    if blocker is not None:
        decisions = [Decision.Outcome.REFUSED]
        if "accept" in shown:
            lines.append(str(DECISION_MESSAGES[blocker]))
    approvals = approval_state(call, reader, requirements_now(call))
    if approvals is not None and shown.get("approvals") != _approvals_text(approvals):
        lines += approval_lines(approvals)
    return _Changes(lines, decisions, content_changed=False)


def _closing_lines(call: Call, reader: AbstractUser) -> list[str]:
    """Return the lines of a call that waits no more: its status, then who and when."""
    # An accepted call is not final, so its page asks this every 2 s: one read of
    # the decisions, whatever the number of approvers.
    prefetch_related_objects([call], decisions_with_persons())
    status = gettext("Decision: %(status)s.") % {"status": call.get_status_display()}
    lines = [f"{DECISION_MESSAGES[ALREADY_DECIDED]} {status}"]
    outcome = outcome_line(call)
    if outcome:
        lines.append(outcome)
    closing = closing_decision(call)
    if closing is not None:
        by = deciders_text(call, reader)
        lines.append(f"{by} · {time_text(closing.decided_at)}")
    return lines
