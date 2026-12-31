"""The page of one proposed rule, and its links on the page of a tool.

A proposal is computed at each load (``read_proposals()``) and stored nowhere.
Its address holds a keyed hash and no value (``rules.proposal_address``), so the
address tells nothing to the logs of the web server or to the history of the
browser.
"""

from dataclasses import dataclass
from datetime import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import AbstractUser
from django.core.paginator import Page, Paginator
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.utils.http import urlencode
from django.utils.translation import gettext, ngettext
from django.views.decorators.http import require_http_methods

from reststroke.models import Tool
from reststroke.pages.decision_view import tool_sentence
from reststroke.pages.inbox import (
    ROWS_PER_PAGE,
    _not_found,
    decidable_calls,
    inbox_tabs,
    tool_name,
)
from reststroke.pages.proposal_text import (
    proposal_consequences,
    proposal_effect,
    proposal_sentence,
    proposal_source,
)
from reststroke.pages.sign_in_bound import sign_in_bound
from reststroke.pages.text_parts import Part, text_of
from reststroke.rights import (
    can_read_proposals,
    can_write_proposed_rule,
    covers_proposals,
)
from reststroke.rules.from_proposal import ProposalWrite, write_rule_from_proposal
from reststroke.rules.proposal_address import find_proposal, proposal_token
from reststroke.rules.proposals import ProposalsRead, read_proposals

FOLLOW_UP = "reststroke_inbox:follow_up"
PROPOSAL = "reststroke_inbox:proposal"
TOOL_PAGE = "reststroke_inbox:follow_up_tool"
CALLS_SHOWN = 20


@dataclass(frozen=True)
class ProposalLink:
    """A link from the page of a tool to the page of one proposal.

    Attributes:
        sentence: The rule as a sentence, in parts, hidden characters escaped.
        url: The page of the proposal, with no value in it.
    """

    sentence: list[Part]
    url: str


@dataclass(frozen=True)
class ProposedCall:
    """A call of a proposal on its page: its number, its link and its decision time."""

    number: int
    url: str
    decided_at: datetime


def _proposal_url(tool_id: int, token: str) -> str:
    return reverse(PROPOSAL, args=[tool_id, token])


def readable_proposals(user: AbstractUser, tool: Tool) -> ProposalsRead | None:
    """Return the proposals of a tool that the person may read, or None.

    None means no right to read the proposals, or a level of the person below the
    calls that they read (``covers_proposals()``), because a missing proposal
    would tell them something of a call that they cannot open.

    Args:
        user: The reader.
        tool: The tool.
    """
    if not can_read_proposals(user, tool):
        return None
    read = read_proposals(tool)
    return read if covers_proposals(user, tool, read.level) else None


@dataclass(frozen=True)
class ProposalLinks:
    """The proposals of a tool, as the page of the tool lists them.

    Attributes:
        lead: The sentence above the links.
        page: The page of links, ``ROWS_PER_PAGE`` at a time, most calls first.
        links: The links of the page.
        calls_query: The query part that keeps this page of links when a link
            changes the page of the calls of the tool; empty for the first.
    """

    lead: str
    page: Page
    links: list[ProposalLink]
    calls_query: str


def proposal_links(
    user: AbstractUser, tool: Tool, number: str | None
) -> ProposalLinks | None:
    """Return the links to the proposals of a tool, or None when there are none to show.

    None is for a person who may not read the proposals
    (``readable_proposals()``), and for a tool with no proposal.

    Args:
        user: The reader.
        tool: The tool.
        number: The page of links asked for (``proposals_page`` of the query); a
            wrong value gives the nearest page.
    """
    read = readable_proposals(user, tool)
    if read is None or not read.proposals:
        return None
    page = Paginator(read.proposals, ROWS_PER_PAGE).get_page(number)
    name = tool_name(tool)
    links = [
        ProposalLink(
            proposal_sentence(name, proposal),
            _proposal_url(tool.pk, proposal_token(tool.pk, proposal)),
        )
        for proposal in page
    ]
    total = len(read.proposals)
    lead = ngettext(
        "A rule is proposed from past decisions.",
        "%(total)s rules are proposed from past decisions.",
        total,
    ) % {"total": total}
    query = urlencode({"proposals_page": page.number}) if page.number > 1 else ""
    return ProposalLinks(lead, page, links, query)


@login_required
@sign_in_bound
@require_http_methods(["GET", "HEAD"])
def proposal_page(request: HttpRequest, tool_id: int, token: str) -> HttpResponse:
    """Show one proposed rule, or say that it is gone.

    The page is for a person who may both decide the calls to the tool and write
    its rules: it shows texts of real calls, and the right to write rules opens
    no call. Any other reader, and a tool that does not exist, get the same
    not-found response, whatever the token. A person whose level is below the
    calls that the proposals read gets one sentence and no proposal, the same
    page for any token, because a missing proposal would tell something of a
    call that they cannot open (``covers_proposals()``). A reader who may read
    them and whose token names no proposal gets the page "gone" with a link to
    the page of the tool. The page writes nothing, names no requester and no
    person who decided, and its queries do not grow with the number of calls.

    Args:
        request: The request of a logged-in person.
        tool_id: The pk of the tool.
        token: The token of the address (``proposal_token()``).
    """
    tool = Tool.objects.filter(pk=tool_id).first()
    if tool is None or not can_read_proposals(request.user, tool):
        return _not_found(request)
    read = read_proposals(tool)
    context = {
        "tool_name": tool_name(tool),
        "tool_url": reverse(TOOL_PAGE, args=[tool.pk]),
        "tabs": inbox_tabs(request.user, FOLLOW_UP, len(decidable_calls(request.user))),
        "above": not covers_proposals(request.user, tool, read.level),
        "proposal": None,
    }
    proposal = None if context["above"] else find_proposal(tool.pk, token, read)
    if proposal is not None:
        sentence = proposal_sentence(tool_name(tool), proposal)
        context |= {
            "proposal": proposal,
            "sentence": sentence,
            "title": text_of(sentence),
            "what": tool_sentence(tool),
            "source": proposal_source(proposal),
            "effect": proposal_effect(proposal),
            "consequences": proposal_consequences(proposal),
            "total": len(proposal.calls),
            "calls_shown": CALLS_SHOWN,
            "calls": [
                ProposedCall(
                    call.call_id,
                    reverse("reststroke_inbox:decision", args=[call.call_id]),
                    call.decided_at,
                )
                for call in proposal.calls[:CALLS_SHOWN]
            ],
            "write_url": reverse(
                "reststroke_inbox:write_proposed_rule", args=[tool.pk, token]
            ),
            "may_write": can_write_proposed_rule(request.user, tool),
        }
    status = 404 if proposal is None and not context["above"] else 200
    return render(request, "reststroke/inbox/proposal.html", context, status=status)


def _write_message(outcome: ProposalWrite) -> str:
    if outcome == ProposalWrite.WRITTEN:
        return gettext(
            "The rule is written. Another person must activate it, in the admin."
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
def write_proposed_rule(request: HttpRequest, tool_id: int, token: str) -> HttpResponse:
    """Write a rule text in observation mode from a proposal, then show the tool.

    The address names the proposal by its token and the body holds nothing but
    the CSRF token, so no value of a call comes back from the browser or reaches
    a log (``find_proposal()`` reads the proposal again). A tool that does not
    exist and a person who lacks one of the two rights or the permission to add a
    rule (see ``write_rule_from_proposal()``) get the not-found response,
    whatever the token. Else the page of the tool shows a message: the text waits
    for a second person, or the proposal no longer holds, or the person is below
    the level of the calls that the proposals read. Only a POST writes.

    Args:
        request: The request of a logged-in person.
        tool_id: The pk of the tool.
        token: The token of the address (``proposal_token()``).
    """
    tool = Tool.objects.filter(pk=tool_id).first()
    if tool is None or not can_write_proposed_rule(request.user, tool):
        return _not_found(request)
    outcome = write_rule_from_proposal(request.user, tool_id, token)
    if outcome == ProposalWrite.FORBIDDEN:
        return _not_found(request)
    level = messages.SUCCESS if outcome == ProposalWrite.WRITTEN else messages.WARNING
    messages.add_message(request, level, _write_message(outcome))
    return HttpResponseRedirect(reverse(TOOL_PAGE, args=[tool_id]))
