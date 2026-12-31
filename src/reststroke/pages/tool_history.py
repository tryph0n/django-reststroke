"""The pages about the rules of a tool: on trial, and the write of a proposal.

The calls of a tool are a view of the page Follow-up (``pages.follow_up``), which links here.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import AbstractUser
from django.core.paginator import Paginator
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.utils.translation import gettext
from django.views.decorators.http import require_http_methods

from reststroke.models import AuditEntry, Rule, RuleText, RuleVersion, Tool
from reststroke.pages.decision_view import (
    rule_text,
)
from reststroke.pages.inbox import (
    ROWS_PER_PAGE,
    _not_found,
    decidable_calls,
    inbox_tabs,
    tool_name,
)
from reststroke.pages.reasons import reason_label
from reststroke.pages.sign_in_bound import sign_in_bound
from reststroke.rights import (
    can_decide,
    can_write_proposed_rule,
    can_write_rules,
)
from reststroke.rules.evaluation import (
    OBSERVED_ACCEPT,
    OBSERVED_ACCEPT_WAITS,
    OBSERVED_ASK,
    OBSERVED_FAILED,
    OBSERVED_REFUSE,
)
from reststroke.rules.from_proposal import ProposalWrite, write_rule_from_proposal
from reststroke.utils.characters import show_hidden

HISTORY_TAB = "reststroke_inbox:follow_up"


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
class ToolLink:
    """A link from the page of a tool to a page about its rules.

    Attributes:
        label: The text of the link.
        url: The page.
    """

    label: str
    url: str


def tool_links(user: AbstractUser, tool: Tool) -> list[ToolLink]:
    """Return the links to the rules of a tool that the person may read, when there are some.

    The rights are those of the pages: a person who decides the tool or writes its
    rules reads its rules on trial. A link shows only when its page has something
    to show. The page of a tool lists these links in the order that they have
    here. The proposed rules are listed apart (``pages.proposal_page``).

    Args:
        user: The reader.
        tool: The tool.
    """
    links = []
    if (can_decide(user, tool) or can_write_rules(user, tool)) and (
        AuditEntry.objects.filter(
            call__tool=tool, reason_code__in=OBSERVATION_CODES
        ).exists()
        or Rule.objects.filter(
            tool=tool, in_force__mode=RuleText.Mode.OBSERVATION
        ).exists()
    ):
        links.append(
            ToolLink(
                gettext("Rules on trial"),
                reverse("reststroke_inbox:tool_observation", args=[tool.pk]),
            )
        )
    return links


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


OBSERVATION_CODES = (
    OBSERVED_ACCEPT,
    OBSERVED_ACCEPT_WAITS,
    OBSERVED_REFUSE,
    OBSERVED_ASK,
    OBSERVED_FAILED,
)


@login_required
@sign_in_bound
@require_http_methods(["GET", "HEAD"])
def tool_observation(request: HttpRequest, tool_id: int) -> HttpResponse:
    """List what the rules in observation on a tool would have given, newest first.

    The page is for a person who may decide the calls to the tool or write its
    rules, and shows no link to a call and no requester, because the right to
    write rules does not open a call in detail. Any other reader, and a tool that
    does not exist, get the same not-found response. The entries are selected by
    their five observation codes and are not joined to ``Rule``: an entry cites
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
            "tool_name": tool_name(tool),
            "rows": rows,
            "page": page,
            "tabs": tabs,
        },
    )


def _write_message(outcome: ProposalWrite) -> str:
    if outcome == ProposalWrite.WRITTEN:
        return gettext(
            'The rule is written, with the mode "On trial". Its text waits for '
            "another person to activate it in the admin."
        )
    if outcome == ProposalWrite.ABOVE:
        return gettext(
            "Some earlier calls to this tool are above your sensitivity level, so "
            "no rule is written."
        )
    return gettext("This proposal no longer holds, so no rule is written.")


@login_required
@sign_in_bound
@require_http_methods(["POST"])
def write_proposed_rule(request: HttpRequest, tool_id: int) -> HttpResponse:
    """Write a rule text in observation mode from a proposal, then show the tool.

    The request gives the effect, the argument name and the text of the
    proposal and nothing else. A tool that does not exist, a person who lacks
    one of the two rights or the permission to add a rule (see
    ``write_rule_from_proposal()``) get the not-found response. Else the page of
    the tool shows a message: the text waits for a second person, or the
    proposal no longer holds, or the person is below the level of the calls that
    the proposals read. Only a POST writes.

    Args:
        request: The request of a logged-in person.
        tool_id: The pk of the tool.
    """
    tool = Tool.objects.filter(pk=tool_id).first()
    if tool is None or not can_write_proposed_rule(request.user, tool):
        return _not_found(request)
    outcome = write_rule_from_proposal(
        request.user,
        tool_id,
        request.POST.get("effect", ""),
        request.POST.get("argument", ""),
        request.POST.get("value", ""),
    )
    if outcome == ProposalWrite.FORBIDDEN:
        return _not_found(request)
    level = messages.SUCCESS if outcome == ProposalWrite.WRITTEN else messages.WARNING
    messages.add_message(request, level, _write_message(outcome))
    return HttpResponseRedirect(
        reverse("reststroke_inbox:follow_up_tool", args=[tool_id])
    )
