"""The page "Follow-up": what happened to the calls, in one menu of views.

Each view keeps the right of the page that it replaces. A view that a person may
not see is not in their menu, and its address gives the not-found page. A view
plugs in as one ``FollowView`` of ``VIEWS``: its slug is in its address, ``shown_to()``
is its right, and ``build()`` gives the template and the context of its body. A
view that is not built yet has ``elsewhere``, the URL name of the page where it
lives, and the menu leads there.
"""

from collections.abc import Callable, Collection
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import AbstractUser
from django.core.paginator import Paginator
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils.functional import Promise
from django.utils.http import urlencode
from django.utils.translation import gettext, gettext_lazy, pgettext
from django.views.decorators.http import require_http_methods

from reststroke.calls.arrivals import refusals_of
from reststroke.models import Call, Decision
from reststroke.pages.call_steps import call_again_advice, tool_text
from reststroke.pages.decision_view import (
    ListedValue,
    call_sentence,
    closing_decision,
    decisions_with_persons,
    listed_value,
    status_text,
)
from reststroke.pages.inbox import (
    ROWS_PER_PAGE,
    _not_found,
    closing_of,
    decidable_calls,
    inbox_tabs,
)
from reststroke.pages.reasons import page_reason, split_reason
from reststroke.pages.sign_in_bound import sign_in_bound
from reststroke.pages.team_counts import (
    PeriodForm,
    count_decisions,
    counts_visible,
    person_counts,
)
from reststroke.rights import CallAccess, call_access, can_decide_any, history_tools
from reststroke.statuses import CallStatus
from reststroke.utils.characters import show_hidden, show_lines

FOLLOW_UP = "reststroke_inbox:follow_up"
FOLLOW_UP_VIEW = "reststroke_inbox:follow_up_view"


def opens_in_inbox(access: CallAccess | None) -> bool:
    """Return whether the page of the call opens in the inbox for this right.

    Staff who only view the calls in the admin read the call there, not here, so a
    row gives them no link. A requester who may not decide the call has no page here
    yet either.

    Args:
        access: The right of the reader to the call (``call_access()``).
    """
    return access is CallAccess.DECIDES


@dataclass(frozen=True)
class CallSight:
    """What a reader may see of one call in a list of the page.

    A reader who may not open a call reads the sentence of its tool and nothing
    that the agent chose: neither the value nor the details of a refusal, which
    can repeat it. The sentence is the same for each call of the tool.

    Attributes:
        action: The sentence of the tool (``call_sentence()``).
        url: The decision page of the call, "" when it does not open in the inbox
            for the reader.
        value: The main argument of the call; None when the reader may not open the
            call, or when it has none.
        emptied: Whether to say "Content emptied" in place of the value.
        may_open: Whether the reader may read the value and the details of a
            refusal.
    """

    action: str
    url: str
    value: ListedValue | None
    emptied: bool
    may_open: bool


def call_sight(call: Call, right: CallAccess | None) -> CallSight:
    """Return what the reader may see of the call, from one call and one right.

    Every view that lists calls, whatever it starts from (a decision, a call, a
    tool), gets the link, the value and the details through this function.

    Args:
        call: The call, with its tool loaded.
        right: The right of the reader to the call (``call_access()``).
    """
    opens = right is not None
    return CallSight(
        action=call_sentence(call),
        url=(
            reverse("reststroke_inbox:decision", args=[call.pk])
            if opens_in_inbox(right)
            else ""
        ),
        value=listed_value(call) if opens else None,
        emptied=opens and call.content_emptied_at is not None,
        may_open=opens,
    )


@dataclass(frozen=True)
class DecidedRow:
    """One row of the view "Decided by me".

    Attributes:
        call_id: The number of the call.
        sight: What the reader may see of the call.
        decision: What the reader decided.
        reason: The label of the reason of a refusal, "" for an acceptance.
        details: The details of the refusal, or the sentence that says that only
            the persons who open the call read them.
        status: The status of the call now, with its outcome (``status_text()``).
        result: What the tool did (``tool_text()``).
        failed: Whether the tool failed.
        requester: The user name of the requester, in its visible form.
        proof: How reststroke knows the requester (``Call.requester_proof``).
        agent: The name of the agent, in its visible form.
        decided_at: When the reader decided.
    """

    call_id: int
    sight: CallSight
    decision: str
    reason: str
    details: str
    status: str
    result: str
    failed: bool
    requester: str
    proof: str
    agent: str
    decided_at: datetime


def decided_rows(
    decisions: Collection[Decision], access: dict[int, CallAccess | None]
) -> list[DecidedRow]:
    """Return one row for each decision, in the order given.

    What the reader sees of each call comes from ``call_sight()``.

    Args:
        decisions: The decisions, each with its call, its tool, the requester and
            the agent of the call loaded.
        access: The right of the reader to each call (``call_access()``), by pk.
    """
    rows = []
    for decision in decisions:
        call = decision.call
        sight = call_sight(call, access[call.pk])
        reason, details = "", ""
        if decision.outcome == Decision.Outcome.REFUSED:
            reason, details = split_reason(
                page_reason(
                    decision,
                    "",
                    call.content_emptied_at is not None,
                    may_open=sight.may_open,
                )
            )
        rows.append(
            DecidedRow(
                call_id=call.pk,
                sight=sight,
                decision=str(decision.get_outcome_display()),
                reason=reason,
                details=details,
                status=status_text(call),
                result=tool_text(call),
                failed=call.outcome == Call.Outcome.FAILED,
                requester=show_hidden(call.requester.get_username()),
                proof=call.requester_proof,
                agent=show_hidden(call.agent.name),
                decided_at=decision.decided_at,
            )
        )
    return rows


def _decided_body(request: HttpRequest) -> tuple[str, dict[str, Any]]:
    decisions = (
        Decision.objects.filter(decided_by=request.user)
        .select_related("call__tool", "call__requester", "call__agent")
        .order_by("-decided_at", "-pk")
    )
    page = Paginator(decisions, ROWS_PER_PAGE).get_page(request.GET.get("page"))
    access = call_access(request.user, [decision.call for decision in page])
    return "reststroke/inbox/follow_decided.html", {
        "rows": decided_rows(list(page), access),
        "page": page,
    }


@dataclass(frozen=True)
class NamedRow:
    """One call of the view "In my name".

    Attributes:
        call: The call, with its agent and tool loaded.
        sight: What the reader may see of the call.
        decision: The decision on the call now: waiting, accepted, refused or
            expired.
        by: Who closed it: the user name of a person, "a rule", or "" for a call
            that nobody decided.
        reason: For a refused call, its reason as a page shows it; "".
        advice: How to have a call that a person refused made again
            (``call_again_advice()``).
        result: What the tool did (``tool_text()``).
        status: The status with the result of the tool, for the line of a call
            that a rule accepted (``status_text()``).
        waits: Whether the call waits for a decision, so that its deadline shows.
        by_rule: Whether a rule accepted the call.
    """

    call: Call
    sight: CallSight
    decision: str
    by: str
    reason: str
    advice: tuple[str, ...]
    result: str
    status: str
    waits: bool
    by_rule: bool


@dataclass(frozen=True)
class NamedGroup:
    """The calls of one request of the reader, with its message once.

    Attributes:
        agent: The name of the agent, in its visible form.
        contact: The name of the contact group of the agent, in its visible form;
            "" when it has none.
        when: When the newest call of the group arrived.
        message: The message of the requester, in its visible form; "" for a call
            that stands alone.
        shown: The calls that a person or the reststroke decided, or that wait.
        by_rule: The calls that a rule accepted, one line for all of them.
    """

    agent: str
    contact: str
    when: datetime
    message: str
    shown: list[NamedRow]
    by_rule: list[NamedRow]


def _decision_word(call: Call) -> str:
    if call.status == CallStatus.PENDING:
        return gettext("Waiting")
    if call.status in (CallStatus.ACCEPTED, CallStatus.FORWARDED):
        return pgettext("call status", "Accepted")
    return str(call.get_status_display())


def named_groups(
    calls: Collection[Call],
    reader: AbstractUser,
    access: dict[int, CallAccess | None],
) -> list[NamedGroup]:
    """Group the calls that pass on the same request of the reader.

    A request is the same agent, the same session and the same message. A call whose
    message is empty or emptied stands alone. The groups keep the order of their
    newest call, and the calls in a group keep their order.

    Args:
        calls: The calls of the reader, newest first, each with its agent, its
            contact group and its tool loaded, and its decisions readable.
        reader: The reader, to whom a refused call gives its advice.
        access: The right of the reader to each call (``call_access()``), by pk.
    """
    refusals = refusals_of(calls)
    groups: dict[tuple[object, ...], NamedGroup] = {}
    for call in calls:
        key = (
            (call.session_id, call.requester_message)
            if call.requester_message.strip()
            else (call.pk,)
        )
        if key not in groups:
            groups[key] = NamedGroup(
                agent=show_hidden(call.agent.name),
                contact=(
                    show_hidden(call.agent.contact.name) if call.agent.contact else ""
                ),
                when=call.created_at,
                message="\n".join(show_lines(call.requester_message)),
                shown=[],
                by_rule=[],
            )
        closed = call.status != CallStatus.PENDING
        sight = call_sight(call, access[call.pk])
        closing = (
            closing_of(call, None, refusals, may_open=sight.may_open)
            if closed
            else None
        )
        last = closing_decision(call)
        by_a_rule = last if last is not None and last.decided_by_id is None else None
        accepted_by_rule = (
            by_a_rule is not None and by_a_rule.outcome == Decision.Outcome.ACCEPTED
        )
        row = NamedRow(
            call=call,
            sight=sight,
            decision=_decision_word(call),
            by=(
                gettext("a rule")
                if by_a_rule is not None
                else (closing.by if closing is not None else "")
            ),
            reason=(closing.reason or "") if closing else "",
            advice=call_again_advice(call, last, reader),
            result=tool_text(call),
            status=status_text(call),
            waits=call.status == CallStatus.PENDING,
            by_rule=accepted_by_rule,
        )
        (groups[key].by_rule if accepted_by_rule else groups[key].shown).append(row)
    return list(groups.values())


def _named_body(request: HttpRequest) -> tuple[str, dict[str, Any]]:
    calls = (
        Call.objects.filter(requester=request.user)
        .select_related("tool", "agent__contact")
        .prefetch_related(decisions_with_persons(), "audit_entries")
        .order_by("-created_at", "-pk")
    )
    # A page can cut a group in two: the next page then holds the rest, with the
    # message again, so that no call stands without it.
    page = Paginator(calls, ROWS_PER_PAGE).get_page(request.GET.get("page"))
    return "reststroke/inbox/follow_mine.html", {
        "groups": named_groups(
            list(page), request.user, call_access(request.user, list(page))
        ),
        "page": page,
    }


def _counts_body(request: HttpRequest) -> tuple[str, dict[str, Any]]:
    """Build the view "Decisions by person".

    The reader gives a first and a last day in the query (``first`` and ``last``,
    as ``YYYY-MM-DD``); without a valid period the view shows the form with its
    errors and no figure. A row shows a person with at least one decision in the
    period.
    """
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
    return "reststroke/inbox/follow_counts.html", {
        "form": form,
        "rows": rows,
        "page": page,
        "query": query,
        "period": period,
    }


@dataclass(frozen=True)
class FollowView:
    """One view of the page "Follow-up".

    Attributes:
        slug: The name of the view in its address.
        label: The text of its entry in the menu.
        shown_to: Whether the person may see the view.
        count: The number that follows the label, or None for no number.
        build: The template and the context of the body of the view, for a request
            of a person who may see it. None while the view lives elsewhere.
        elsewhere: The URL name of the page that shows the view until ``build`` is
            written.
    """

    slug: str
    label: str | Promise
    shown_to: Callable[[AbstractUser], bool]
    count: Callable[[AbstractUser], int] | None = None
    build: Callable[[HttpRequest], tuple[str, dict[str, Any]]] | None = None
    elsewhere: str = ""


VIEWS = (
    FollowView(
        slug="decided",
        label=gettext_lazy("Decided by me"),
        shown_to=can_decide_any,
        count=lambda user: Decision.objects.filter(decided_by=user).count(),
        build=_decided_body,
    ),
    FollowView(
        slug="mine",
        label=gettext_lazy("In my name"),
        shown_to=lambda user: user.is_active,
        count=lambda user: Call.objects.filter(requester=user).count(),
        build=_named_body,
    ),
    FollowView(
        slug="counts",
        label=gettext_lazy("Decisions by person"),
        shown_to=counts_visible,
        build=_counts_body,
    ),
    FollowView(
        slug="tools",
        label=gettext_lazy("By tool"),
        shown_to=lambda user: history_tools(user).exists(),
        elsewhere="reststroke_inbox:history",
    ),
)


@dataclass(frozen=True)
class FollowEntry:
    """One entry of the menu of the page.

    Attributes:
        label: The text of the entry.
        count: The number after it, or None.
        url: The page of the view.
        current: Whether the page shows this view.
    """

    label: str
    count: int | None
    url: str
    current: bool


def views_of(user: AbstractUser) -> list[FollowView]:
    """Return the views that the person may see, in the order of the menu."""
    return [view for view in VIEWS if view.shown_to(user)]


def menu_of(
    user: AbstractUser, views: list[FollowView], current: str
) -> list[FollowEntry]:
    """Return the entries of the menu for these views.

    Args:
        user: The reader.
        views: The views that the reader may see (``views_of()``).
        current: The slug of the view that the page shows.
    """
    return [
        FollowEntry(
            label=str(view.label),
            count=view.count(user) if view.count else None,
            url=reverse(
                view.elsewhere or FOLLOW_UP_VIEW,
                args=[] if view.elsewhere else [view.slug],
            ),
            current=view.slug == current,
        )
        for view in views
    ]


@login_required
@sign_in_bound
@require_http_methods(["GET", "HEAD"])
def follow_up(request: HttpRequest, slug: str | None = None) -> HttpResponse:
    """Show a view of the page "Follow-up".

    Without a slug the page opens on "Decided by me", or on "In my name" for a
    person who may decide no tool. A view that the person may not see, or that does
    not exist, gives the not-found page.

    Args:
        request: The request of a logged-in person. ``page`` gives the page of
            ``ROWS_PER_PAGE`` rows, and a wrong value gives the nearest page.
        slug: The name of the view in the address.
    """
    views = views_of(request.user)
    current = next((view for view in views if slug is None or view.slug == slug), None)
    if current is None or current.build is None:
        return _not_found(request)
    template, context = current.build(request)
    return render(
        request,
        template,
        {
            **context,
            "title": str(current.label),
            "menu": menu_of(request.user, views, current.slug),
            "tabs": inbox_tabs(
                request.user, FOLLOW_UP, len(decidable_calls(request.user))
            ),
        },
    )
