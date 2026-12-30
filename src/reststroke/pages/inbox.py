"""The views of the inbox (see ``reststroke.inbox_urls``)."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import AbstractUser
from django.core.paginator import Paginator
from django.db.models import prefetch_related_objects
from django.http import (
    Http404,
    HttpRequest,
    HttpResponse,
    HttpResponseNotAllowed,
    HttpResponseRedirect,
)
from django.shortcuts import render
from django.urls import reverse
from django.utils.http import urlencode
from django.utils.translation import gettext
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from django.views.defaults import page_not_found

from reststroke.agent_entries import stop_agent
from reststroke.calls.arrivals import refusals_of
from reststroke.calls.decisions import (
    ALREADY_DECIDED,
    FINGERPRINT_MISMATCH,
    OTHER,
    DecisionRefused,
    acceptance_blocker,
    approved_by,
    decide,
)
from reststroke.models import Call, Decision, Rule
from reststroke.pages.after_decision import (
    GUARDED,
    already_done,
    call_after,
    done_message,
    guarded_url,
)
from reststroke.pages.call_sort import choice_of, headers_of, sort_rows
from reststroke.pages.call_steps import call_steps
from reststroke.pages.decision_messages import (
    CLICK_MESSAGES,
    DECISION_MESSAGES,
    NO_FINGERPRINT_MESSAGE,
    NO_REASON_MESSAGE,
    click_message,
    fingerprint_was_missing,
    personal_rule_message,
    refused_too_late,
)
from reststroke.pages.decision_view import (
    SHOW_NEW_CONTENT,
    RefusalForm,
    above_rights_mark,
    approvals_missing,
    build_decision_view,
    call_sentence,
    closing_decision,
    deciders_text,
    decisions_with_persons,
    refusal_form_again,
    sends_data_out_mark,
    status_text,
)
from reststroke.pages.notification_choice import NotificationChoiceForm
from reststroke.pages.reasons import page_reason, person_reason
from reststroke.pages.refresh import refresh_answer, state_url
from reststroke.pages.rule_link import rule_url
from reststroke.pages.sign_in_bound import (
    refused_for_sign_in,
    sign_in_bound,
    sign_in_refused,
)
from reststroke.pages.team_counts import (
    PeriodForm,
    count_decisions,
    counts_visible,
    person_counts,
)
from reststroke.rights import (
    NO_RIGHT_TO_DECIDE,
    OWN_CALL_ABOVE_RIGHTS,
    OWN_CALL_RESERVED,
    can_decide_any,
    decision_refusal,
    may_stop_agent,
    persons_with_choices_for,
    rule_tools,
)
from reststroke.rules.in_force import requirements_now, rules_in_force
from reststroke.rules.personal import (
    offers_personal_rule,
    personal_rule_on,
    personal_rules_of,
    remove_personal_rule,
)
from reststroke.sign_in_ways import sign_in_allowed
from reststroke.statuses import CallStatus
from reststroke.utils.characters import show_hidden, show_lines

ACCEPTED = Decision.Outcome.ACCEPTED
REFUSED = Decision.Outcome.REFUSED

# The tag of the message that the page ends with a link to the reason field.
REASON_TAG = "reason"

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
    and refuse URLs take a POST. A decision concerns the call of the URL only. After
    it, the page of the next call opens (``call_after()``), or the list.
    It carries the fingerprint of what the page showed and always goes through
    ``decide()``, which checks the right, the status, the fingerprint and the
    deadline again and audits a refusal. The view catches the refusal and
    redirects to the page of the same call, which shows why, so that a request inside a
    transaction keeps the audit entry.

    A session whose sign-in way is not allowed gets the 403 page of
    ``sign_in_refused()`` instead of the 404 response, whether the call exists
    or not. Only an acceptance or a refusal POST goes on to ``decide()``, which
    audits the refused attempt of a call that exists.

    Args:
        request: The request of a logged-in person.
        call_id: The pk of the call.
        outcome: ``ACCEPTED`` or ``REFUSED`` on the decision URLs, else None.

    Returns:
        The page, a redirect to a page of the inbox, the 404 response or the 403
        page.
    """
    call = Call.objects.select_related("tool", "agent").filter(pk=call_id).first()
    posting = request.method == "POST" and outcome is not None
    if not posting and not sign_in_allowed(request):
        return sign_in_refused(request)
    if call is None:
        if posting and not sign_in_allowed(request):
            return sign_in_refused(request)
        return _not_found(request)
    page_url = reverse("reststroke_inbox:decision", args=[call.pk])
    if posting:
        return _decide(request, call, outcome, page_url)
    if decision_refusal(request.user, call) is not None:
        return _not_found(request)
    if request.method == "POST":
        return HttpResponseNotAllowed(["GET", "HEAD"])
    if outcome is not None:
        return HttpResponseRedirect(page_url)
    return _show(request, call)


@never_cache
@login_required
@sign_in_bound
@require_http_methods(["GET", "HEAD"])
def decision_state(request: HttpRequest, call_id: int) -> HttpResponse:
    """Return the state of a call as JSON, for its open decision page.

    It changes nothing. A call that does not exist and a call that the person may
    not decide both get the not-found response, as on the page.

    Args:
        request: The request of a logged-in person, with what the page showed
            (``reststroke.pages.refresh.state_url()``).
        call_id: The pk of the call.
    """
    call = Call.objects.select_related("tool", "agent").filter(pk=call_id).first()
    if call is None or decision_refusal(request.user, call) is not None:
        return _not_found(request)
    return refresh_answer(request, call)


@login_required
@sign_in_bound
@require_http_methods(["GET", "HEAD", "POST"])
def stop_agent_page(request: HttpRequest, call_id: int) -> HttpResponse:
    """Ask to confirm the stop of the agent of a call, and stop it on a POST.

    The agent is the one of the call of the URL, never one that the form names.
    A call that does not exist, a call that the person may not decide and a
    person with no right to stop agents all get the not-found response, so the
    page does not show that the call exists; the view returns it and never
    raises it (see ``_not_found()``). A GET changes nothing. For an agent that
    is already stopped, neither method offers the stop: both redirect to the
    decision page.

    Args:
        request: The request of a logged-in person.
        call_id: The pk of the call.

    Returns:
        The confirm page, a redirect to the decision page, or the 404 response.
    """
    call = Call.objects.select_related("tool", "agent").filter(pk=call_id).first()
    if call is None or not may_stop_agent(request.user, call):
        return _not_found(request)
    page_url = reverse("reststroke_inbox:decision", args=[call.pk])
    if not call.agent.is_active:
        return HttpResponseRedirect(page_url)
    if request.method == "POST":
        stop_agent(call.agent, request.user)
        messages.success(
            request,
            gettext("The agent %(name)s is stopped. Its open calls are refused.")
            % {"name": show_hidden(call.agent.name)},
        )
        return HttpResponseRedirect(page_url)
    return render(
        request,
        "reststroke/inbox/stop_agent.html",
        {
            "call": call,
            "agent_name": show_hidden(call.agent.name),
            "stop_url": reverse("reststroke_inbox:stop_agent", args=[call.pk]),
            "page_url": page_url,
        },
    )


# Each exit before decide() answers sign_in_refused() for a barred way.
def _decide(
    request: HttpRequest, call: Call, outcome: str, page_url: str
) -> HttpResponse:
    reason = reason_code = ""
    if outcome == REFUSED and SHOW_NEW_CONTENT in request.POST:
        if not sign_in_allowed(request):
            return sign_in_refused(request)
        if decision_refusal(request.user, call) is not None:
            return _not_found(request)
        return _show(request, call, refusal_form_again(request.POST))
    if outcome == REFUSED and decision_refusal(request.user, call) is None:
        form = RefusalForm(request.POST)
        if not form.is_valid():
            if not sign_in_allowed(request):
                return sign_in_refused(request)
            return _refuse_without_reason(request, call, form)
        # The form asks for a text and no code: the text is the details of "other".
        reason_code, reason = OTHER, form.cleaned_data["reason"]
    posted = request.POST.get("fingerprint", "")
    personal = outcome == ACCEPTED and bool(request.POST.get("personal_rule"))
    try:
        decision = decide(
            call,
            request.user,
            outcome,
            reason,
            reason_code=reason_code,
            fingerprint=posted,
            personal_rule=personal,
            request=request,
        )
    except Call.DoesNotExist:
        # The audit purge removed the call after the page read it.
        if not sign_in_allowed(request):
            return sign_in_refused(request)
        return _not_found(request)
    except DecisionRefused as refused:
        # The entry of the refused attempt is written. The person gets the 403
        # page, not a redirect to a page that shows the call.
        if refused_for_sign_in(refused, request):
            return sign_in_refused(request)
        if refused.reason_code in _RIGHT_CODES:
            return _not_found(request)
        if fingerprint_was_missing(refused, call, posted):
            messages.error(request, str(NO_FINGERPRINT_MESSAGE))
        else:
            call.refresh_from_db(fields=["status"])
            if already_done(
                refused.reason_code,
                call,
                request.user,
                outcome,
                reason_code,
                reason,
                posted,
            ):
                # The browser drops the answer to a first click when a second one
                # comes, so this answer says all that the first one said.
                rule = (
                    personal_rule_on(request.user, call.tool)
                    if personal and call.tool
                    else None
                )
                return _open_next(request, call, outcome, rule)
            messages.error(request, click_message(refused.reason_code))
            if refused_too_late(refused, outcome):
                # The person gets the new content and the reason that they typed.
                return _show(request, call, refusal_form_again(request.POST))
    else:
        return _open_next(request, decision.call, outcome, decision.personal_rule)
    return HttpResponseRedirect(page_url)


def _open_next(
    request: HttpRequest, call: Call, outcome: str, personal_rule: Rule | None
) -> HttpResponse:
    """Leave a call that the person decided: say so on the page that comes next."""
    messages.success(request, done_message(call, request.user, outcome))
    if personal_rule is not None:
        messages.info(request, personal_rule_message(personal_rule))
    following = call_after(call, decidable_calls(request.user))
    if following is None:
        return HttpResponseRedirect(reverse("reststroke_inbox:list"))
    return HttpResponseRedirect(guarded_url(following))


def _refuse_without_reason(
    request: HttpRequest, call: Call, form: RefusalForm
) -> HttpResponse:
    """Answer a click on "Refuse" that came without a reason.

    The page comes back with one line at the top. A call that waits no more, or
    whose content changed, says so before the missing reason: writing a reason
    would not help. The missing reason says it with a link to the field, and the
    field gets the focus.
    """
    posted = request.POST.get("fingerprint", "")
    computed = call.compute_fingerprint()
    if call.status != CallStatus.PENDING:
        messages.error(request, str(CLICK_MESSAGES[ALREADY_DECIDED]))
    elif posted != computed:
        if fingerprint_was_missing(DecisionRefused(FINGERPRINT_MISMATCH), call, posted):
            messages.error(request, str(NO_FINGERPRINT_MESSAGE))
        else:
            messages.error(request, str(CLICK_MESSAGES[FINGERPRINT_MISMATCH]))
    else:
        messages.error(request, str(NO_REASON_MESSAGE), extra_tags=REASON_TAG)
        form.fields["reason"].widget.attrs["autofocus"] = True
        return _show(request, call, form)
    return _show(request, call, refusal_form_again(request.POST))


def _accept_blocked(call: Call, user: AbstractUser, fingerprint: str) -> str:
    """Return why a pending call cannot be accepted, or "" when it can."""
    code = acceptance_blocker(call, user, fingerprint)
    return "" if code is None else str(DECISION_MESSAGES[code])


@dataclass(frozen=True)
class Closing:
    """What a row of a list says about how its call was closed.

    Attributes:
        by: Who decided: the user name, with "(you)" for the reader, or
            the rule with its version ("rule N, version V", "rule N" when the
            decision stores no version); for an accepted call that needed several
            approvals, each person who accepted, apart by commas (see
            ``deciders_text()``); "" when no decision gave the status of the call.
        reason: For a refused call, its reason as a page shows it
            (``page_reason()``): the label of the code that the gate got with
            "no" (a code with no label as is), and for a refusal by a person the
            details; None for any other call, and for a refusal with no audit
            entry left.
    """

    by: str
    reason: str | None


def closing_of(
    call: Call,
    user: AbstractUser | None,
    refusals: Mapping[int, tuple[str, datetime]],
    *,
    may_open: bool,
) -> Closing:
    """Return how a closed call was closed, as the rows of the lists show it.

    The closing decision is the last decision of the call when its outcome gave
    the status: an acceptance for an accepted or forwarded call, a refusal for a
    refused call. An expired call has none, and nor has a call refused at
    arrival or before the forward, which no rule and no person decided. An
    accepted call that changes waits again and keeps its acceptance, so the last
    decision of an expired or refused call can be an acceptance that did not
    close it.

    The reason of a refused call comes from ``page_reason()``: what the gate gets
    (``refusals_of()``), and the details of a refusal by a person, which the
    gate does not get.

    Args:
        call: A call that is not pending, with its ``decisions`` readable.
        user: The person who reads the page, who sees "(you)" after their own
            name; None for a page that shows the plain user name.
        refusals: What ``refusals_of()`` gave for a set of calls that holds
            this call, so that a page of many calls reads the lists of the
            agents in one query.
        may_open: Whether the reader may open the call (``call_access()``), and
            so read the details of a refusal by a person.
    """
    last = closing_decision(call)
    reason = None
    if call.pk in refusals:
        code, _moment = refusals[call.pk]
        reason = page_reason(
            last, code, call.content_emptied_at is not None, may_open=may_open
        )
    return Closing(by=deciders_text(call, user), reason=reason)


@dataclass(frozen=True)
class NextCall:
    """The call that expires after the one of the page (``call_after()``).

    Attributes:
        number: The number of the call.
        sentence: What the call does (``call_sentence()``).
        url: The decision page of the call, with its guard (``guarded_url()``).
    """

    number: int
    sentence: str
    url: str


def _show(
    request: HttpRequest, call: Call, form: RefusalForm | None = None
) -> HttpResponse:
    pending = call.status == CallStatus.PENDING
    fingerprint = call.compute_fingerprint()
    accept_blocked = _accept_blocked(call, request.user, fingerprint)
    decision_view = build_decision_view(call, request.user)
    approvals = decision_view.approvals
    prefetch_related_objects([call], decisions_with_persons(), "audit_entries")
    steps = call_steps(call, request.user, approvals)
    reader_accepted = pending and call.pk in approved_by(request.user, [call])
    decidable = decidable_calls(request.user)
    following = call_after(call, decidable)
    return render(
        request,
        "reststroke/inbox/decision.html",
        {
            "call": call,
            "call_label": show_hidden(str(call)),
            "own_call": call.requester_id == request.user.pk,
            "page_error": any(
                message.level == messages.ERROR
                for message in messages.get_messages(request)
            ),
            "reason_tag": REASON_TAG,
            "decision_view": decision_view,
            "rule_url": rule_url(request, decision_view.rule_citation),
            "pending": pending,
            "steps": steps,
            "reader_accepted": reader_accepted,
            "approvals_missing": approvals_missing(approvals),
            "content_changed": fingerprint != call.fingerprint,
            "outcome_succeeded": call.outcome == Call.Outcome.SUCCEEDED,
            "deadline_passed": call.deadline_passed(),
            "next_call": (
                None
                if following is None
                else NextCall(
                    number=following.pk,
                    sentence=call_sentence(following),
                    url=guarded_url(following),
                )
            ),
            "guarded": GUARDED in request.GET,
            "accept_blocked": accept_blocked,
            "offer_personal_rule": pending and offers_personal_rule(request.user, call),
            "fingerprint": fingerprint,
            "refusal_form": form or RefusalForm(),
            "accept_url": reverse("reststroke_inbox:accept", args=[call.pk]),
            "refuse_url": reverse("reststroke_inbox:refuse", args=[call.pk]),
            "state_url": state_url(
                reverse("reststroke_inbox:state", args=[call.pk]),
                decision_view,
                fingerprint,
                offers_acceptance=not accept_blocked,
            ),
            "page_url": reverse("reststroke_inbox:decision", args=[call.pk]),
            "list_url": reverse("reststroke_inbox:list"),
            "stop_agent_url": (
                reverse("reststroke_inbox:stop_agent", args=[call.pk])
                if call.agent.is_active and may_stop_agent(request.user, call)
                else None
            ),
            "tabs": inbox_tabs(
                request.user, "reststroke_inbox:decision", len(decidable)
            ),
        },
    )


@dataclass(frozen=True)
class ListedCall:
    """One row of the list of the calls that a person can decide.

    Attributes:
        call: The call, with its agent, requester, tool and kind already
            loaded.
        tool: The server and the name of the tool, with each hidden character
            shown as a visible escape.
        kind: The name of the kind of work in its visible form, or "No kind".
        agent: The name of the agent in its visible form.
        requester: The user name of the requester in its visible form.
        message: The message of the requester, with each hidden character shown
            as a visible escape; its line feeds stay.
        sends_data_out: Whether the call shows the mark "may send data out"
            (``sends_data_out_mark()``).
        above_rights: The mark of a call above the rights of its requester, or
            "" for a call within them.
        url: The decision page of the call.
    """

    call: Call
    tool: str
    kind: str
    agent: str
    requester: str
    message: str
    sends_data_out: bool
    above_rights: str
    url: str


def decidable_calls(user: AbstractUser) -> list[Call]:
    """Return the pending calls that the user may decide, oldest first.

    ``decision_refusal()`` is the check of the decision page, so the list never
    holds a call that the page would refuse. Its answer depends on the call only
    through its tool, its sensitivity level now (``requirements_now()``), whether
    the user is its requester, and its class of rights: it is asked once for each
    such combination, not once for each call, so the number of queries does not
    grow with the number of calls. The rules in force of the tools of all the
    calls are read in one query.

    A call that waits for more acceptances after the user's own is left out,
    because the user cannot accept it again; its decision page still opens, for
    the refusal. That answer depends on the call, so it is not in the cache
    above: ``approved_by()`` reads it for all the calls in one query.

    Args:
        user: The logged-in person.
    """
    calls = list(
        Call.objects.filter(status=CallStatus.PENDING).select_related(
            "tool", "agent", "requester", "kind"
        )
    )
    rules_of_tools = rules_in_force({call.tool_id for call in calls})
    answers: dict[tuple[int | None, int, bool, str], bool] = {}
    decidable = []
    for call in calls:
        rules = rules_of_tools[call.tool_id]
        level = requirements_now(call, rules).level
        key = (call.tool_id, level, call.requester_id == user.pk, call.rights_class)
        if key not in answers:
            answers[key] = decision_refusal(user, call, rules) is None
        if answers[key]:
            decidable.append(call)
    approved = approved_by(user, decidable)
    return [call for call in decidable if call.pk not in approved]


@dataclass(frozen=True)
class InboxTab:
    """One tab of the navigation of the inbox pages.

    Attributes:
        label: The text of the tab.
        url: The page of the tab.
        current: Whether the page that shows the tabs is this one.
    """

    label: str
    url: str
    current: bool


def inbox_tabs(user: AbstractUser, current: str, to_decide: int) -> list[InboxTab]:
    """Return the tabs that the user sees, for the nav block of the base template.

    Each inbox view calls this with the pending calls that it already loaded, so
    the count costs no query. The tab "Calls to decide" shows only to a person
    who may decide the calls to at least one tool: any other person has no call
    to decide. The tab "Decided" shows to the same people, the tab "History" to
    them and to the people who write rules on a tool, and the
    tab "Calls in my name", the tab "My rules" and the tab "Notifications" to
    every person. The tab "Decision counts" shows only to a person for whom
    ``counts_visible()`` is true. Later pages add their tabs here.

    Args:
        user: The logged-in person.
        current: The name of the URL of the page that shows the tabs.
        to_decide: The number of calls that the user may decide
            (``decidable_calls()``).
    """
    tabs = []
    decides = can_decide_any(user)
    if decides:
        tabs.append(
            InboxTab(
                label=f"{gettext('Calls to decide')} ({to_decide})",
                url=reverse("reststroke_inbox:list"),
                current=current == "reststroke_inbox:list",
            )
        )
        tabs.append(
            InboxTab(
                label=gettext("Decided"),
                url=reverse("reststroke_inbox:decided"),
                current=current == "reststroke_inbox:decided",
            )
        )
    if decides or rule_tools(user).exists():
        tabs.append(
            InboxTab(
                label=gettext("History"),
                url=reverse("reststroke_inbox:history"),
                current=current == "reststroke_inbox:history",
            )
        )
    tabs.append(
        InboxTab(
            label=gettext("Calls in my name"),
            url=reverse("reststroke_inbox:mine"),
            current=current == "reststroke_inbox:mine",
        )
    )
    tabs.append(
        InboxTab(
            label=gettext("My rules"),
            url=reverse("reststroke_inbox:rules"),
            current=current == "reststroke_inbox:rules",
        )
    )
    tabs.append(
        InboxTab(
            label=gettext("Notifications"),
            url=reverse("reststroke_inbox:notifications"),
            current=current == "reststroke_inbox:notifications",
        )
    )
    if counts_visible(user):
        tabs.append(
            InboxTab(
                label=gettext("Decision counts"),
                url=reverse("reststroke_inbox:team_counts"),
                current=current == "reststroke_inbox:team_counts",
            )
        )
    return tabs


@login_required
@sign_in_bound
@require_http_methods(["GET", "HEAD"])
def call_list(request: HttpRequest) -> HttpResponse:
    """List the pending calls that the logged-in person may decide, in one table.

    The list shows the calls as they were when the page loaded: a call that is
    decided or expires afterwards says so on its decision page. A person who may
    decide no tool goes to the page of the calls in their name, because this list
    is always empty for them.

    Args:
        request: The request of a logged-in person.
    """
    if not can_decide_any(request.user):
        return HttpResponseRedirect(reverse("reststroke_inbox:mine"))
    calls = decidable_calls(request.user)
    rows = [
        ListedCall(
            call=call,
            tool=show_hidden(f"{call.server_name}/{call.tool_name}"),
            kind=show_hidden(call.kind.name) if call.kind_id else gettext("No kind"),
            agent=show_hidden(call.agent.name),
            requester=show_hidden(call.requester.get_username()),
            message="\n".join(show_lines(call.requester_message)),
            sends_data_out=sends_data_out_mark(call),
            above_rights=above_rights_mark(call),
            url=reverse("reststroke_inbox:decision", args=[call.pk]),
        )
        for call in calls
    ]
    choice = choice_of(request.GET)
    tabs = inbox_tabs(request.user, "reststroke_inbox:list", len(calls))
    return render(
        request,
        "reststroke/inbox/list.html",
        {
            "rows": sort_rows(rows, choice),
            "headers": headers_of(choice),
            "tabs": tabs,
        },
    )


ROWS_PER_PAGE = 100


@dataclass(frozen=True)
class DecidedCall:
    """One row of the list of the decisions that a person made.

    Attributes:
        decision: The decision, with its call and the requester of the call
            already loaded.
        tool: The server and the name of the tool, with each hidden character
            shown as a visible escape.
        status: The status of the call now, with its outcome when it was
            forwarded (``status_text()``). It is not the decision: an accepted call
            can be refused before the forward.
        reason: For a refusal, the reason that the person gave
            (``person_reason()``); "" for an acceptance.
        url: The decision page of the call.
    """

    decision: Decision
    tool: str
    status: str
    reason: str
    url: str


@login_required
@sign_in_bound
@require_http_methods(["GET", "HEAD"])
def decided_list(request: HttpRequest) -> HttpResponse:
    """List the decisions that the logged-in person made, newest first.

    Only the decisions of this person: a decision by a rule or by another person
    is not listed. The page asks for no right to decide, so a person who lost a
    right still sees their past decisions; the link of a row then answers "not
    found", because the decision page checks the right at each visit.

    Args:
        request: The request of a logged-in person. ``page`` gives the page of
            ``ROWS_PER_PAGE`` rows, and a wrong value gives the nearest page.
    """
    decisions = (
        Decision.objects.filter(decided_by=request.user)
        .select_related("call__requester")
        .order_by("-decided_at", "-pk")
    )
    page = Paginator(decisions, ROWS_PER_PAGE).get_page(request.GET.get("page"))
    rows = [
        DecidedCall(
            decision=decision,
            tool=show_hidden(f"{decision.call.server_name}/{decision.call.tool_name}"),
            status=status_text(decision.call),
            reason=(
                person_reason(decision, decision.call.content_emptied_at is not None)
                if decision.outcome == REFUSED
                else ""
            ),
            url=reverse("reststroke_inbox:decision", args=[decision.call_id]),
        )
        for decision in page
    ]
    tabs = inbox_tabs(
        request.user, "reststroke_inbox:decided", len(decidable_calls(request.user))
    )
    return render(
        request,
        "reststroke/inbox/decided.html",
        {"rows": rows, "page": page, "tabs": tabs},
    )


@dataclass(frozen=True)
class NamedCall:
    """One row of the list of the calls that name a person as the requester.

    Attributes:
        call: The call, with its agent and tool already loaded.
        tool: The server and the name of the tool, with each hidden character
            shown as a visible escape.
        status: The status of the call, with its outcome when it was forwarded
            (``status_text()``).
        decided_by: The user name of the person, or the rule with its version
            ("rule N, version V"; "rule N" when none is stored), that gave the
            status of the call; "" for any other call.
        reason: For a refused call, its reason as a page shows it (``Closing``);
            "" for any other call.
        message: The message of the requester, in its visible form, with its
            line breaks; "" when there is none.
        contact: The name of the contact group of the agent, in its visible
            form; "" when the agent has none.
        waits: Whether the call waits for a decision, so that its deadline shows.
    """

    call: Call
    tool: str
    status: str
    decided_by: str
    reason: str
    message: str
    contact: str
    waits: bool


@login_required
@sign_in_bound
@require_http_methods(["GET", "HEAD"])
def named_list(request: HttpRequest) -> HttpResponse:
    """List the calls that name the logged-in person as the requester.

    Newest first. The rows hold no link: a requester may not open the decision page of a
    call that they cannot decide. The decisions and the audit entries of the page are
    loaded at once, and ``refusals_of()`` reads the lists of the agents for all the rows
    in one query, and the lists of the persons who accepted in one more when a row has
    ``no_right_to_decide``, so the number of queries does not grow with the number of
    rows.

    Args:
        request: The request of a logged-in person. ``page`` gives the page of
            ``ROWS_PER_PAGE`` rows, and a wrong value gives the nearest page.
    """
    calls = (
        Call.objects.filter(requester=request.user)
        .select_related("tool", "agent__contact")
        .prefetch_related(decisions_with_persons(), "audit_entries")
        .order_by("-created_at", "-pk")
    )
    page = Paginator(calls, ROWS_PER_PAGE).get_page(request.GET.get("page"))
    refusals = refusals_of(page)
    rows = []
    for call in page:
        closing = (
            closing_of(call, None, refusals, may_open=True)
            if call.status != CallStatus.PENDING
            else None
        )
        rows.append(
            NamedCall(
                call=call,
                tool=show_hidden(f"{call.server_name}/{call.tool_name}"),
                status=status_text(call),
                decided_by=closing.by if closing else "",
                reason=(closing.reason or "") if closing else "",
                message="\n".join(show_lines(call.requester_message)),
                contact=(
                    show_hidden(call.agent.contact.name) if call.agent.contact else ""
                ),
                waits=call.status == CallStatus.PENDING,
            )
        )
    tabs = inbox_tabs(
        request.user, "reststroke_inbox:mine", len(decidable_calls(request.user))
    )
    return render(
        request,
        "reststroke/inbox/mine.html",
        {"rows": rows, "page": page, "tabs": tabs},
    )


@dataclass(frozen=True)
class PersonalRuleRow:
    """One row of the list of the personal rules of a person.

    Attributes:
        rule: The rule, with its tool, its version in force and its waiting text
            already loaded.
        tool: The server and the name of the tool, with each hidden character
            shown as a visible escape.
        remove_url: The page that removes the rule.
    """

    rule: Rule
    tool: str
    remove_url: str


@login_required
@sign_in_bound
@require_http_methods(["GET", "HEAD"])
def personal_rules(request: HttpRequest) -> HttpResponse:
    """List the personal rules of the logged-in person, with their state.

    Each row shows the tool and the state of the rule today (``Rule.state``):
    "Waits for activation" until a second person activates the rule, then
    "Active" while it decides the calls, "Ended" or "Not yet in force" outside
    its dates, or "On trial" when it records and decides nothing; a change
    that waits is added to it. The page holds one form for each rule, which
    removes it. It lists no rule of another person.

    Args:
        request: The request of a logged-in person.
    """
    rows = [
        PersonalRuleRow(
            rule=rule,
            tool=show_hidden(str(rule.tool)),
            remove_url=reverse("reststroke_inbox:remove_rule", args=[rule.pk]),
        )
        for rule in personal_rules_of(request.user)
    ]
    tabs = inbox_tabs(
        request.user, "reststroke_inbox:rules", len(decidable_calls(request.user))
    )
    return render(request, "reststroke/inbox/rules.html", {"rows": rows, "tabs": tabs})


@login_required
@sign_in_bound
@require_http_methods(["GET", "HEAD"])
def help_page(request: HttpRequest) -> HttpResponse:
    """Show the help of the inbox: how to judge a call and how to word a refusal.

    Every signed-in person gets the same text, sorted by task, whatever their
    rights. The text holds no value that a host sets.

    Args:
        request: The request of a logged-in person.
    """
    tabs = inbox_tabs(
        request.user, "reststroke_inbox:help", len(decidable_calls(request.user))
    )
    return render(request, "reststroke/inbox/help.html", {"tabs": tabs})


@login_required
@sign_in_bound
@require_http_methods(["GET", "HEAD"])
def team_counts(request: HttpRequest) -> HttpResponse:
    """Show how many calls each person of the teams of the reader accepted and refused.

    The page answers "not found" while the setting ``RESTSTROKE_DECISION_COUNTS``
    is off, and to a reader to whom ``persons_with_visible_counts()`` gives
    nobody, so it does not show that it exists. The reader gives a first and a
    last day in the query (``first`` and ``last``, as ``YYYY-MM-DD``); without a
    valid period the page shows the form with its errors and no figure. A row
    shows a person with at least one decision in the period.

    Args:
        request: The request of a logged-in person. ``page`` gives the page of
            ``ROWS_PER_PAGE`` rows, and a wrong value gives the nearest page.
    """
    if not counts_visible(request.user):
        return _not_found(request)
    form = PeriodForm(request.GET)
    rows, page, query, period = [], None, "", None
    if form.is_valid():
        period = form.cleaned_data
        counts = count_decisions(request.user, period["first"], period["last"])
        page = Paginator(counts, ROWS_PER_PAGE).get_page(request.GET.get("page"))
        rows = person_counts(list(page))
        query = urlencode(
            {"first": period["first"].isoformat(), "last": period["last"].isoformat()}
        )
    tabs = inbox_tabs(
        request.user, "reststroke_inbox:team_counts", len(decidable_calls(request.user))
    )
    return render(
        request,
        "reststroke/inbox/team_counts.html",
        {
            "form": form,
            "rows": rows,
            "page": page,
            "query": query,
            "period": period,
            "tabs": tabs,
        },
    )


@dataclass(frozen=True)
class ChoosablePerson:
    """One person in the list of the persons whose choice the reader may set.

    Attributes:
        name: The user name, with each hidden character shown as a visible escape.
        url: The page of the choice of the person.
    """

    name: str
    url: str


@login_required
@sign_in_bound
@require_http_methods(["GET", "HEAD", "POST"])
def notification_choices(
    request: HttpRequest, person_id: int | None = None
) -> HttpResponse:
    """Show the notification choice of a person, and store it on a POST.

    Without ``person_id`` the page is the reader's own. With one, it is the
    person of the URL, only when ``persons_with_choices_for()`` gives them to the
    reader; any other id, and none that exists, gets the not-found response (see
    ``_not_found()``), on a GET and on a POST, so the page does not show that
    the person exists. The rule is read again at each request, so a reader who
    lost a team between the page and the save changes nothing for its members.
    A reader to whom the rule gives other persons also sees their list, with
    ``ROWS_PER_PAGE`` rows on a page.

    Args:
        request: The request of a logged-in person. ``page`` gives the page of
            the list of persons, and a wrong value gives the nearest page.
        person_id: The pk of the person whose choice is set, or None for the
            reader.
    """
    allowed = persons_with_choices_for(request.user)
    target_id = request.user.pk if person_id is None else person_id
    target = allowed.filter(pk=target_id).first()
    if target is None:
        return _not_found(request)
    own = target.pk == request.user.pk
    page_url = (
        reverse("reststroke_inbox:notifications")
        if own
        else reverse("reststroke_inbox:person_notifications", args=[target.pk])
    )
    if request.method == "POST":
        form = NotificationChoiceForm(target, request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, gettext("The notification choice is saved."))
            return HttpResponseRedirect(page_url)
    else:
        form = NotificationChoiceForm(target)
    others = allowed.exclude(pk=request.user.pk).order_by(
        get_user_model().USERNAME_FIELD, "pk"
    )
    page = Paginator(others, ROWS_PER_PAGE).get_page(request.GET.get("page"))
    persons = [
        ChoosablePerson(
            name=show_hidden(other.get_username()),
            url=reverse("reststroke_inbox:person_notifications", args=[other.pk]),
        )
        for other in page
    ]
    tabs = inbox_tabs(
        request.user,
        "reststroke_inbox:notifications",
        len(decidable_calls(request.user)),
    )
    return render(
        request,
        "reststroke/inbox/notifications.html",
        {
            "form": form,
            "action": page_url,
            "own": own,
            "person_name": show_hidden(target.get_username()),
            "persons": persons,
            "page": page,
            "tabs": tabs,
        },
    )


@login_required
@sign_in_bound
@require_http_methods(["POST"])
def remove_rule_page(request: HttpRequest, rule_id: int) -> HttpResponse:
    """Remove a personal rule of the logged-in person, then show the list.

    A rule that does not exist, that has no person, or that the person may not
    remove gets the not-found response, so the page does not show that the rule
    exists; the view returns it and never raises it (see ``_not_found()``). The
    rule of another person is removed by a person with the right to write the
    rules of its tool, in the admin.

    Args:
        request: The request of a logged-in person.
        rule_id: The pk of the rule.
    """
    own = Rule.objects.filter(pk=rule_id, person=request.user).exists()
    if not own or not remove_personal_rule(rule_id, request.user):
        return _not_found(request)
    messages.success(
        request,
        gettext(
            "The rule is removed. Your next calls to this tool go by its "
            "other rules, and wait for a person when no rule decides them."
        ),
    )
    return HttpResponseRedirect(reverse("reststroke_inbox:rules"))
