"""What the pages of one call share: the inbox and the admin show the same facts.

The templates are in ``reststroke/call/``. Each page adds its own addresses to
``call_context()``, and gives its own buttons to ``reststroke/call/slip.html``.
"""

from collections.abc import Callable
from typing import Any

from django.contrib import messages
from django.db.models import prefetch_related_objects
from django.http import HttpRequest

from reststroke.calls.decisions import (
    acceptance_blocker,
    approved_by,
    decisions_with_persons,
)
from reststroke.calls.value_copy import ValueToCopy
from reststroke.models import Call
from reststroke.pages.call_steps import call_steps
from reststroke.pages.copy_field import CopyField, copy_field
from reststroke.pages.decision_messages import DECISION_MESSAGES
from reststroke.pages.decision_view import build_decision_view
from reststroke.pages.reason_form import ReasonForm, reason_form
from reststroke.pages.rule_link import rule_url
from reststroke.rules.personal import offers_personal_rule
from reststroke.statuses import CallStatus
from reststroke.utils.characters import show_hidden


def call_context(
    request: HttpRequest,
    call: Call,
    call_url: Callable[[int], str],
    form: ReasonForm | None = None,
    copy: CopyField | None = None,
) -> dict[str, Any]:
    """Return what the templates of ``reststroke/call/`` read, except the addresses.

    A page adds ``refuse_url``, ``accept_url`` and ``page_url`` while the call
    waits, ``state_url`` when it follows the call (``refresh.state_url()``), and
    ``stop_agent_url`` when the reader may stop the agent.

    Args:
        request: The request of a person who may decide the call.
        call: The call, in any status.
        call_url: The page of another call on this site, from its number, for the
            facts that cite a call.
        form: The form of the refusal to show, else a new one.
        copy: The field of the copy as a click left it, else a new one.

    Returns:
        The context. ``acceptance`` is the code of ``acceptance_blocker()``, "" when
        nothing stops the acceptance, and ``accept_blocked`` is its text.
        ``copy_field`` is the field in which the person copies the value to accept.
    """
    pending = call.status == CallStatus.PENDING
    fingerprint = call.compute_fingerprint()
    acceptance = acceptance_blocker(call, request.user, fingerprint) or ""
    prefetch_related_objects([call], decisions_with_persons(), "audit_entries")
    decision_view = build_decision_view(call, request.user, call_url)
    return {
        "call": call,
        "call_label": show_hidden(str(call)),
        "own_call": call.requester_id == request.user.pk,
        "page_error": any(
            message.level == messages.ERROR
            for message in messages.get_messages(request)
        ),
        "decision_view": decision_view,
        "rule_url": rule_url(request, decision_view.rule_citation),
        "pending": pending,
        "steps": call_steps(call, request.user, decision_view.approvals),
        "reader_accepted": pending and call.pk in approved_by(request.user, [call]),
        "content_changed": fingerprint != call.fingerprint,
        "outcome_succeeded": call.outcome == Call.Outcome.SUCCEEDED,
        "deadline_passed": call.deadline_passed(),
        "acceptance": acceptance,
        "accept_blocked": DECISION_MESSAGES.get(acceptance, ""),
        "offer_personal_rule": pending and offers_personal_rule(request.user, call),
        "fingerprint": fingerprint,
        "refusal_form": form or reason_form(call, request.user),
        # The one field that the template shows and the refresh flag reads: a call
        # that cannot be accepted shows none.
        "copy_field": (
            CopyField(ValueToCopy(None))
            if acceptance
            else copy or copy_field(call, decision_view.value_to_copy)
        ),
    }
