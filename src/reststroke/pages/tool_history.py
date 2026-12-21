"""The history of the calls of each tool, for the people who decide them."""

from collections.abc import Iterable
from dataclasses import dataclass

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from reststroke.calls.arrivals import refusals_of
from reststroke.models import AuditEntry, Call, RuleText, RuleVersion, Tool
from reststroke.pages.decision_view import decisions_with_persons, rule_text
from reststroke.pages.inbox import (
    ROWS_PER_PAGE,
    _not_found,
    closing_of,
    decidable_calls,
    inbox_tabs,
)
from reststroke.pages.reasons import reason_label
from reststroke.rights import can_decide, can_write_rules, decision_tools, history_tools
from reststroke.rules.evaluation import (
    OBSERVED_ACCEPT,
    OBSERVED_ASK,
    OBSERVED_FAILED,
    OBSERVED_REFUSE,
)
from reststroke.statuses import CallStatus
from reststroke.utils.characters import show_hidden

HISTORY_TAB = "reststroke_inbox:history"


@dataclass(frozen=True)
class ListedTool:
    """One row of the list of the tools whose history a person may read.

    Attributes:
        name: The server and the name of the tool, in their visible form.
        url: The history of the tool, "" when the reader may not decide it.
        observation_url: The observation page of the tool.
    """

    name: str
    url: str
    observation_url: str


@dataclass(frozen=True)
class ObservedRow:
    """One row of the observation page of a tool.

    Attributes:
        entry: The observation entry, with its call already loaded.
        rule: The rule as it was cited, with its version when known.
        given: The label of what the rule alone would have given.
        level: The sensitivity level that the rule gives, for an "ask" rule
            whose version is still stored; ``None`` for any other row.
        approvals: The number of approvals that the rule asks for, in the same
            case; ``None`` for any other row.
    """

    entry: AuditEntry
    rule: str
    given: str
    level: int | None
    approvals: int | None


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


@login_required
@require_http_methods(["GET", "HEAD"])
def tool_list(request: HttpRequest) -> HttpResponse:
    """List the tools that the logged-in person reads in the tab "History".

    The tools whose calls the person may decide, with a link to the history, and
    the tools on which the person writes rules. Each row links to the
    observation page. A person with neither right on any tool gets the
    not-found response, so the page does not show that it exists.

    Args:
        request: The request of a logged-in person. ``page`` gives the page of
            ``ROWS_PER_PAGE`` rows, and a wrong value gives the nearest page.
    """
    tools = history_tools(request.user).order_by("server", "name", "pk")
    page = Paginator(tools, ROWS_PER_PAGE).get_page(request.GET.get("page"))
    if page.paginator.count == 0:
        return _not_found(request)
    decided = set(
        decision_tools(request.user)
        .filter(pk__in=[tool.pk for tool in page])
        .values_list("pk", flat=True)
    )
    rows = [
        ListedTool(
            name=show_hidden(f"{tool.server}/{tool.name}"),
            url=(
                reverse("reststroke_inbox:tool_history", args=[tool.pk])
                if tool.pk in decided
                else ""
            ),
            observation_url=reverse(
                "reststroke_inbox:tool_observation", args=[tool.pk]
            ),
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

    A tool that does not exist and a tool whose calls the person may not decide get the
    same not-found response. The page writes nothing. The decisions and the audit
    entries of the page are loaded at once, and ``refusals_of()`` reads the lists of the
    agents for all the rows in one query, and the lists of the persons who accepted in
    one more when a row has ``no_right_to_decide``, so the number of queries does not
    grow with the number of rows.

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
        .select_related("agent", "requester", "tool")
        .prefetch_related(decisions_with_persons(), "audit_entries")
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
                decided_by=closing.by if closing else "",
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


def _ask_versions(
    entries: Iterable[AuditEntry],
) -> dict[tuple[str, int | None], RuleVersion]:
    """Return each "ask" version that the entries cite, in one query.

    The key is the rule as the entry cites it and the version number. A version
    of another effect, and a version that is gone, are left out.
    """
    cited = {(entry.rule, entry.rule_version) for entry in entries}
    rules = {rule for rule, version in cited if version is not None}
    versions = {version for rule, version in cited if version is not None}
    if not rules:
        return {}
    return {
        (row.rule, row.number): row
        for row in RuleVersion.objects.filter(
            rule__in=rules, number__in=versions, effect=RuleText.Effect.ASK
        )
        if (row.rule, row.number) in cited
    }


OBSERVATION_CODES = (OBSERVED_ACCEPT, OBSERVED_REFUSE, OBSERVED_ASK, OBSERVED_FAILED)


@login_required
@require_http_methods(["GET", "HEAD"])
def tool_observation(request: HttpRequest, tool_id: int) -> HttpResponse:
    """List what the rules in observation on a tool would have given, newest first.

    The page is for a person who may decide the calls to the tool or write its
    rules, and shows no link to a call and no requester, because the right to
    write rules does not open a call in detail. Any other reader, and a tool that
    does not exist, get the same not-found response. The entries are selected by
    their four observation codes and are not joined to ``Rule``: an entry cites
    its rule as text, and the rule may be deleted. The calls are loaded with the
    entries, so the number of queries does not grow with the number of rows.

    Args:
        request: The request of a logged-in person. ``page`` gives the page of
            ``ROWS_PER_PAGE`` rows, and a wrong value gives the nearest page.
        tool_id: The pk of the tool.
    """
    tool = Tool.objects.filter(pk=tool_id).first()
    if tool is None or not (
        can_decide(request.user, tool) or can_write_rules(request.user, tool)
    ):
        return _not_found(request)
    entries = (
        AuditEntry.objects.filter(call__tool=tool, reason_code__in=OBSERVATION_CODES)
        .select_related("call")
        .order_by("-created_at", "-pk")
    )
    page = Paginator(entries, ROWS_PER_PAGE).get_page(request.GET.get("page"))
    versions = _ask_versions(page)
    rows = []
    for entry in page:
        version = versions.get((entry.rule, entry.rule_version))
        rows.append(
            ObservedRow(
                entry=entry,
                rule=rule_text(show_hidden(entry.rule), entry.rule_version),
                given=reason_label(entry.reason_code),
                level=None if version is None else version.level,
                approvals=None if version is None else version.approvals_needed,
            )
        )
    tabs = inbox_tabs(request.user, HISTORY_TAB, len(decidable_calls(request.user)))
    return render(
        request,
        "reststroke/inbox/history_observation.html",
        {
            "tool_name": show_hidden(f"{tool.server}/{tool.name}"),
            "rows": rows,
            "page": page,
            "tabs": tabs,
        },
    )
