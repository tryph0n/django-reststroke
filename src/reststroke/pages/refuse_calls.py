"""The page that refuses several calls with one click on a reason.

It has no counterpart that accepts. The address carries no outcome, and this module
only calls ``refuse_calls()``.
"""

from collections.abc import Sequence

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import AbstractUser
from django.db import transaction
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect, QueryDict
from django.shortcuts import render
from django.utils.html import format_html, format_html_join
from django.utils.safestring import SafeString
from django.utils.translation import gettext, ngettext
from django.views.decorators.http import require_http_methods

from reststroke.calls.group_refusal import MOST_CALLS, GroupResult, refuse_calls
from reststroke.models import Call
from reststroke.pages.call_rows import listed_calls
from reststroke.pages.call_sort import choice_of
from reststroke.pages.chosen_kind import asked_kind, inbox_url, is_identifier
from reststroke.pages.inbox import decidable_calls, inbox_tabs
from reststroke.pages.reason_form import ReasonForm
from reststroke.pages.sign_in_bound import sign_in_refused
from reststroke.rights import decision_refusals
from reststroke.sign_in_ways import sign_in_allowed
from reststroke.statuses import CallStatus

CALL_FIELD = "call"


# Each call has its own transaction, also on a host that puts each request in one
# (ATOMIC_REQUESTS): an error on one call must not undo the refusals before it.
@transaction.non_atomic_requests
@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def refuse_calls_page(request: HttpRequest) -> HttpResponse:
    """Show the calls that the person ticked in the list, and refuse them on a POST.

    The page carries the fingerprint of each call as it showed it. When it comes back
    after an error of the reason, it keeps the fingerprints that were sent: a call that
    changed meanwhile is not refused by the next click either.

    A call that does not exist, that the person may not decide or that waits no more
    does not show, and one sentence counts them all: it does not tell that a call
    exists. After the refusal, or when nothing can be refused, the list opens with the
    kind of work and the sort that the person chose there.

    Only a POST with a valid reason goes on to ``refuse_calls()``, which audits each
    attempt from a sign-in way that is not allowed. Any other request from such a
    session gets ``sign_in_refused()`` at once.

    Args:
        request: The request of a logged-in person. ``call`` holds the number of each
            call, in the query for the page and in the form for the refusal.
    """
    form = None
    if request.method == "POST":
        fingerprints = _posted_fingerprints(request.POST)
        numbers = set(fingerprints)
        form = _reason_form(request.POST)
        if 0 < len(numbers) <= MOST_CALLS and form.is_valid():
            return _refuse(request, fingerprints, form)
    else:
        numbers = _numbers(request.GET)
    if not sign_in_allowed(request):
        return sign_in_refused(request)
    if not numbers:
        messages.warning(
            request, gettext("No call is ticked: tick the calls to refuse.")
        )
        return HttpResponseRedirect(_list_url(request))
    if len(numbers) > MOST_CALLS:
        messages.warning(request, _too_many_message())
        return HttpResponseRedirect(_list_url(request))
    calls = _refusable_calls(request.user, numbers)
    if form is None:
        fingerprints = {call.pk: call.compute_fingerprint() for call in calls}
    elif calls:
        messages.error(request, form.top_line())
    if len(calls) < len(numbers):
        messages.warning(request, _left_out_message(len(numbers) - len(calls)))
    if not calls:
        return HttpResponseRedirect(_list_url(request))
    return render(
        request,
        "reststroke/inbox/refuse_calls.html",
        {
            "rows": listed_calls(calls, request.user, asked_kind(request.GET)),
            "fingerprints": fingerprints,
            "refusal_form": form or _reason_form(),
            "page_error": form is not None,
            "refuse_url": _kept_url(request, "refuse_calls"),
            "list_url": _list_url(request),
            "tabs": inbox_tabs(
                request.user,
                "reststroke_inbox:list",
                len(decidable_calls(request.user)),
            ),
        },
    )


def _refuse(
    request: HttpRequest, fingerprints: dict[int, str], form: ReasonForm
) -> HttpResponse:
    result = refuse_calls(
        fingerprints,
        request.user,
        form.cleaned_data["reason_code"],
        form.cleaned_data["details"],
        request,
    )
    # The host may answer something else now than under the lock of a call.
    if result.sign_in_barred or not sign_in_allowed(request):
        return sign_in_refused(request)
    level = (
        messages.SUCCESS if len(result.refused) == result.total else messages.WARNING
    )
    messages.add_message(
        request, level, result_message(result, asked_kind(request.GET))
    )
    return HttpResponseRedirect(_list_url(request))


def result_message(result: GroupResult, kind: str) -> SafeString:
    """Return what a refusal of several calls did, for the list that opens after it.

    The first sentence always shows, also with no call refused. Each other one shows
    only when it counts a call. It holds numbers and links, and no value of a call.

    Args:
        result: What ``refuse_calls()`` returned.
        kind: The kind that the person chose, which each link keeps.
    """
    refused, closed = len(result.refused), len(result.closed)
    changed, withheld = len(result.changed), len(result.withheld)
    if result.total == 1:
        first = gettext("{n} of 1 call refused.")
    else:
        first = ngettext(
            "{n} of {total} calls refused.", "{n} of {total} calls refused.", refused
        )
    sentences = [first.format(n=refused, total=result.total)]
    if closed:
        text = ngettext(
            "{n} was no longer waiting.", "{n} were no longer waiting.", closed
        )
        sentences.append(text.format(n=closed))
    if changed:
        text = ngettext(
            "{n} changed while you were reading and still waits: {calls}.",
            "{n} changed while you were reading and still wait: {calls}.",
            changed,
        )
        links = format_html_join(
            ", ",
            '<a href="{}">{}</a>',
            (
                (inbox_url("decision", Call(pk=number), kind=kind), number)
                for number in result.changed
            ),
        )
        # The text is not markup, so only the links go in unescaped.
        before, _, after = text.partition("{calls}")
        sentences.append(format_html("{}{}{}", before.format(n=changed), links, after))
    if withheld:
        text = ngettext(
            "{n} was not refused: it does not exist, or you may not decide it.",
            "{n} were not refused: they do not exist, or you may not decide them.",
            withheld,
        )
        sentences.append(text.format(n=withheld))
    return format_html_join(" ", "{}", ((sentence,) for sentence in sentences))


def _too_many_message() -> str:
    return ngettext(
        "Nothing is refused: at most {n} call at a time. Tick fewer calls.",
        "Nothing is refused: at most {n} calls at a time. Tick fewer calls.",
        MOST_CALLS,
    ).format(n=MOST_CALLS)


def _left_out_message(count: int) -> str:
    return ngettext(
        "{n} ticked call cannot be refused: it waits no more, or you may not decide it.",
        "{n} ticked calls cannot be refused: they wait no more, or you may not decide "
        "them.",
        count,
    ).format(n=count)


def _numbers(data: QueryDict) -> set[int]:
    """Return the different numbers of calls in the data. A text that is none is dropped."""
    return {int(text) for text in data.getlist(CALL_FIELD) if is_identifier(text)}


def _posted_fingerprints(data: QueryDict) -> dict[int, str]:
    """Return the fingerprint that the form sent for each call, "" when it sent none."""
    return {
        number: data.get(f"fingerprint_{number}", "")
        for number in sorted(_numbers(data))
    }


def _refusable_calls(user: AbstractUser, numbers: set[int]) -> Sequence[Call]:
    """Return the calls that wait and that the user may decide, by number.

    A call that the user already accepted and that waits for other approvals is one of
    them: the user can still refuse it.
    """
    calls = list(
        Call.objects.filter(pk__in=numbers, status=CallStatus.PENDING)
        .select_related("tool", "agent", "requester")
        .order_by("pk")
    )
    refusals = decision_refusals(user, calls)
    return [call for call in calls if refusals[call.pk] is None]


def _reason_form(data: QueryDict | None = None) -> ReasonForm:
    return ReasonForm(
        data,
        arguments=None,
        guarantee=gettext(
            "One click refuses these calls for good. The agent gets only the reason."
        ),
        readers=gettext(
            "Read by the requesters and by the persons who can open these calls, with "
            "your name."
        ),
    )


def _kept_url(request: HttpRequest, name: str) -> str:
    """Return the address of a page with the kind and the sort of the list."""
    return inbox_url(name, kind=asked_kind(request.GET), **choice_of(request.GET).query)


def _list_url(request: HttpRequest) -> str:
    return _kept_url(request, "list")
