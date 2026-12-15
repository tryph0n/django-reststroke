"""The history of the calls of each tool, for the people who decide them."""

from dataclasses import dataclass

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Prefetch
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils.translation import gettext
from django.views.decorators.http import require_http_methods

from reststroke.calls.arrivals import refusals_of
from reststroke.models import Call, Decision, Tool
from reststroke.pages.decision_view import closing_decision
from reststroke.pages.inbox import (
    ROWS_PER_PAGE,
    _not_found,
    closing_of,
    decidable_calls,
    inbox_tabs,
)
from reststroke.rights import can_decide, decision_tools
from reststroke.statuses import CallStatus
from reststroke.utils.characters import show_hidden

HISTORY_TAB = "reststroke_inbox:history"


@dataclass(frozen=True)
class ListedTool:
    """One row of the list of the tools whose history a person may read.

    Attributes:
        name: The server and the name of the tool, in their visible form.
        url: The history of the tool.
    """

    name: str
    url: str


@dataclass(frozen=True)
class HistoryCall:
    """One row of the history of a tool.

    Attributes:
        call: The call, with its requester and agent already loaded.
        url: The decision page of the call, which checks its own right.
        decided_by: The user name, or the rule with its version; "" for a call
            that no rule and no person closed.
        reason: For a refused call, the reason that the gate got, in its
            visible form; "" for any other call.
    """

    call: Call
    url: str
    decided_by: str
    reason: str


def _decided_by(call: Call, by: str) -> str:
    """Return who closed the call: ``by``, with the version when a rule did."""
    decision = closing_decision(call)
    if decision is None or decision.decided_by_id is not None:
        return by
    if decision.rule_version is None:
        return by
    return gettext("rule %(rule)s, version %(version)s") % {
        "rule": decision.rule,
        "version": decision.rule_version,
    }


@login_required
@require_http_methods(["GET", "HEAD"])
def tool_list(request: HttpRequest) -> HttpResponse:
    """List the tools whose calls the logged-in person may decide, with a link.

    A person who may decide no tool gets the not-found response, so the page
    does not show that it exists.

    Args:
        request: The request of a logged-in person. ``page`` gives the page of
            ``ROWS_PER_PAGE`` rows, and a wrong value gives the nearest page.
    """
    tools = decision_tools(request.user).order_by("server", "name", "pk")
    page = Paginator(tools, ROWS_PER_PAGE).get_page(request.GET.get("page"))
    if page.paginator.count == 0:
        return _not_found(request)
    rows = [
        ListedTool(
            name=show_hidden(f"{tool.server}/{tool.name}"),
            url=reverse("reststroke_inbox:tool_history", args=[tool.pk]),
        )
        for tool in page
    ]
    tabs = inbox_tabs(request.user, HISTORY_TAB, len(decidable_calls(request.user)))
    return render(
        request,
        "reststroke/inbox/history_tools.html",
        {"rows": rows, "page": page, "tabs": tabs},
    )


@login_required
@require_http_methods(["GET", "HEAD"])
def tool_calls(request: HttpRequest, tool_id: int) -> HttpResponse:
    """List the calls to a tool, newest first, with who decided each.

    A tool that does not exist and a tool whose calls the person may not decide
    get the same not-found response. The page writes nothing. The decisions and
    the audit entries of the page are loaded at once, and ``refusals_of()``
    reads the lists of the agents for all the rows in one query, so the number
    of queries does not grow with the number of rows.

    Args:
        request: The request of a logged-in person. ``page`` gives the page of
            ``ROWS_PER_PAGE`` rows, and a wrong value gives the nearest page.
        tool_id: The pk of the tool.
    """
    tool = Tool.objects.filter(pk=tool_id).first()
    if tool is None or not can_decide(request.user, tool):
        return _not_found(request)
    calls = (
        Call.objects.filter(tool=tool)
        .select_related("agent", "requester")
        .prefetch_related(
            Prefetch(
                "decisions", queryset=Decision.objects.select_related("decided_by")
            ),
            "audit_entries",
        )
        .order_by("-created_at", "-pk")
    )
    page = Paginator(calls, ROWS_PER_PAGE).get_page(request.GET.get("page"))
    refusals = refusals_of(page)
    rows = []
    for call in page:
        closing = (
            closing_of(call, None, refusals)
            if call.status != CallStatus.PENDING
            else None
        )
        rows.append(
            HistoryCall(
                call=call,
                url=reverse("reststroke_inbox:decision", args=[call.pk]),
                decided_by=_decided_by(call, closing.by) if closing else "",
                reason=(closing.reason or "") if closing else "",
            )
        )
    tabs = inbox_tabs(request.user, HISTORY_TAB, len(decidable_calls(request.user)))
    return render(
        request,
        "reststroke/inbox/history_calls.html",
        {
            "tool_name": show_hidden(f"{tool.server}/{tool.name}"),
            "rows": rows,
            "page": page,
            "tabs": tabs,
        },
    )
