"""What the pages of one call share: the inbox and the admin show the same facts.

The templates are in ``reststroke/call/``. Each page adds its own addresses to
``call_context()``, and gives its own buttons to ``reststroke/call/slip.html``.
"""

from typing import Any

from django.contrib import messages
from django.db.models import prefetch_related_objects
from django.http import HttpRequest
from django.utils.html import format_html
from django.utils.translation import gettext

from reststroke.calls.decisions import (
    ALREADY_DECIDED,
    FINGERPRINT_MISMATCH,
    DecisionRefused,
    acceptance_blocker,
    approved_by,
)
from reststroke.models import Call
from reststroke.pages.call_steps import call_steps
from reststroke.pages.decision_messages import (
    CLICK_MESSAGES,
    DECISION_MESSAGES,
    NO_FINGERPRINT_MESSAGE,
    NO_REASON_MESSAGE,
    fingerprint_was_missing,
)
from reststroke.pages.decision_view import (
    RefusalForm,
    build_decision_view,
    decisions_with_persons,
    refusal_form_again,
)
from reststroke.pages.rule_link import rule_url
from reststroke.rules.personal import offers_personal_rule
from reststroke.statuses import CallStatus
from reststroke.utils.characters import show_hidden


def call_context(
    request: HttpRequest, call: Call, form: RefusalForm | None = None
) -> dict[str, Any]:
    """Return what the templates of ``reststroke/call/`` read, except the addresses.

    A page adds ``refuse_url``, ``accept_url`` and ``page_url`` while the call
    waits, ``state_url`` when it follows the call (``refresh.state_url()``), and
    ``stop_agent_url`` when the reader may stop the agent.

    Args:
        request: The request of a person who may decide the call.
        call: The call, in any status.
        form: The form of the refusal to show, else an empty one.

    Returns:
        The context. ``acceptance`` is the code of ``acceptance_blocker()``, "" when
        nothing stops the acceptance, and ``accept_blocked`` is its text.
    """
    pending = call.status == CallStatus.PENDING
    fingerprint = call.compute_fingerprint()
    acceptance = acceptance_blocker(call, request.user, fingerprint) or ""
    decision_view = build_decision_view(call, request.user)
    prefetch_related_objects([call], decisions_with_persons(), "audit_entries")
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
        "refusal_form": form or RefusalForm(),
    }


def form_without_reason(
    request: HttpRequest, call: Call, form: RefusalForm
) -> RefusalForm:
    """Tell why a click on "Refuse" with no reason sent nothing.

    A call that waits no more, or whose content changed, says so before the missing
    reason: writing a reason would not help. The missing reason says it with a link
    to the field, and the field gets the focus.

    Args:
        request: The POST of a person who may decide the call. It gets the message.
        call: The call, as stored now.
        form: The form that refused the reason.

    Returns:
        The form for the page that comes back.
    """
    posted = request.POST.get("fingerprint", "")
    if call.status != CallStatus.PENDING:
        messages.error(request, str(CLICK_MESSAGES[ALREADY_DECIDED]))
    elif posted != call.compute_fingerprint():
        if fingerprint_was_missing(DecisionRefused(FINGERPRINT_MISMATCH), call, posted):
            messages.error(request, str(NO_FINGERPRINT_MESSAGE))
        else:
            messages.error(request, str(CLICK_MESSAGES[FINGERPRINT_MISMATCH]))
    else:
        field = form["reason"]
        messages.error(
            request,
            format_html(
                '{} <a href="#{}">{}</a>',
                NO_REASON_MESSAGE,
                field.auto_id,
                gettext("Correct it"),
            ),
        )
        field.field.widget.attrs["autofocus"] = True
        return form
    return refusal_form_again(request.POST)
