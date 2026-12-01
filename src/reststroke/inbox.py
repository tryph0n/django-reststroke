"""The views of the inbox (see ``reststroke.inbox_urls``)."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import (
    Http404,
    HttpRequest,
    HttpResponse,
    HttpResponseNotAllowed,
    HttpResponseRedirect,
)
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_http_methods
from django.views.defaults import page_not_found

from reststroke.decision_messages import (
    DECISION_DONE,
    DECISION_MESSAGES,
    NO_FINGERPRINT_MESSAGE,
    fingerprint_was_missing,
)
from reststroke.decision_view import RefusalForm, build_decision_view
from reststroke.decisions import (
    ALREADY_DECIDED,
    DEADLINE_PASSED,
    FINGERPRINT_MISMATCH,
    DecisionRefused,
    decide,
)
from reststroke.models import Call, Decision
from reststroke.rights import (
    NO_RIGHT_TO_DECIDE,
    OWN_CALL_ABOVE_RIGHTS,
    OWN_CALL_RESERVED,
    decision_refusal,
)
from reststroke.statuses import CallStatus

ACCEPTED = Decision.Outcome.ACCEPTED
REFUSED = Decision.Outcome.REFUSED

_RIGHT_CODES = frozenset({NO_RIGHT_TO_DECIDE, OWN_CALL_ABOVE_RIGHTS, OWN_CALL_RESERVED})


def _not_found(request: HttpRequest) -> HttpResponse:
    """Return the response for a call that does not exist.

    A call that the person may not decide gets this response too, so that the
    page does not reveal that the call exists. The view returns it, and never
    raises ``Http404``: with ``ATOMIC_REQUESTS``, an exception rolls back the
    audit entry that ``decide()`` wrote for the refused attempt.
    """
    return page_not_found(request, Http404())


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def decision_page(
    request: HttpRequest, call_id: int, outcome: str | None = None
) -> HttpResponse:
    """Show the decision view of a call, and decide it on a POST.

    The outcome comes from the URL, never from the form, and only the accept
    and refuse URLs take a POST. A decision concerns the call of the URL only.
    It carries the fingerprint of what the page showed and always goes through
    ``decide()``, which checks the right, the status, the fingerprint and the
    deadline again and audits a refusal. The view catches the refusal and
    redirects to the page, which shows why, so that a request inside a
    transaction keeps the audit entry.

    Args:
        request: The request of a logged-in person.
        call_id: The pk of the call.
        outcome: ``ACCEPTED`` or ``REFUSED`` on the decision URLs, else None.

    Returns:
        The page, a redirect to it, or the 404 response.
    """
    call = Call.objects.select_related("tool").filter(pk=call_id).first()
    if call is None:
        return _not_found(request)
    page_url = reverse("reststroke_inbox:decision", args=[call.pk])
    if request.method == "POST" and outcome is not None:
        return _decide(request, call, outcome, page_url)
    if decision_refusal(request.user, call) is not None:
        return _not_found(request)
    if request.method == "POST":
        return HttpResponseNotAllowed(["GET", "HEAD"])
    if outcome is not None:
        return HttpResponseRedirect(page_url)
    return _show(request, call)


def _decide(
    request: HttpRequest, call: Call, outcome: str, page_url: str
) -> HttpResponse:
    reason = ""
    if outcome == REFUSED and decision_refusal(request.user, call) is None:
        form = RefusalForm(request.POST)
        if not form.is_valid():
            messages.error(request, form.errors["reason"][0])
            return HttpResponseRedirect(page_url)
        reason = form.cleaned_data["reason"]
    posted = request.POST.get("fingerprint", "")
    try:
        decide(call, request.user, outcome, reason, fingerprint=posted)
    except DecisionRefused as refused:
        if refused.reason_code in _RIGHT_CODES:
            return _not_found(request)
        if fingerprint_was_missing(refused, call, posted):
            messages.error(request, str(NO_FINGERPRINT_MESSAGE))
        else:
            messages.error(request, str(DECISION_MESSAGES[refused.reason_code]))
    else:
        messages.success(request, str(DECISION_DONE[outcome]))
    return HttpResponseRedirect(page_url)


def _accept_blocked(call: Call, fingerprint: str) -> str:
    """Return why a pending call cannot be accepted, or "" when it can."""
    if call.fingerprint != fingerprint:
        return str(DECISION_MESSAGES[FINGERPRINT_MISMATCH])
    if call.deadline_passed():
        return str(DECISION_MESSAGES[DEADLINE_PASSED])
    return ""


def _show(request: HttpRequest, call: Call) -> HttpResponse:
    pending = call.status == CallStatus.PENDING
    fingerprint = call.compute_fingerprint()
    return render(
        request,
        "reststroke/inbox/decision.html",
        {
            "call": call,
            "decision_view": build_decision_view(call),
            "pending": pending,
            "status": call.get_status_display(),
            "not_pending_message": DECISION_MESSAGES[ALREADY_DECIDED],
            "accept_blocked": _accept_blocked(call, fingerprint),
            "fingerprint": fingerprint,
            "refusal_form": RefusalForm(),
            "accept_url": reverse("reststroke_inbox:accept", args=[call.pk]),
            "refuse_url": reverse("reststroke_inbox:refuse", args=[call.pk]),
        },
    )
