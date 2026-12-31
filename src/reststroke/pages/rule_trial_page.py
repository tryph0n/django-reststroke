"""The page of a rule on trial, and its lines on the page of a tool.

A rule on trial decides nothing: ``calls.rule_trials`` reads what it alone would
have done. This module turns these facts into texts, and adds no query on the
calls or on the audit. The address holds the number of a version of the rule and
no text of it, because addresses go to the logs of the web server.
"""

from dataclasses import dataclass, replace
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import AbstractUser
from django.core.paginator import Page
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext
from django.views.decorators.http import require_http_methods

from reststroke.calls.rule_trials import (
    NEWEST_READ,
    TrialCall,
    TrialPage,
    end_limit,
    read_trial,
)
from reststroke.pages.decision_view import time_text, tool_sentence
from reststroke.pages.follow_up import (
    FOLLOW_UP,
    FOLLOW_UP_TOOL,
    ToolRow,
    tool_rows,
)
from reststroke.pages.inbox import (
    ROWS_PER_PAGE,
    _not_found,
    decidable_calls,
    inbox_tabs,
    tool_name,
)
from reststroke.pages.rule_trial_text import (
    alone_text,
    count_sentences,
    grouped,
    no_numbers_sentence,
    no_total_sentence,
    opposite_text,
    rule_sentence,
)
from reststroke.pages.sign_in_bound import sign_in_bound
from reststroke.rights import can_decide


@dataclass(frozen=True)
class TrialRow:
    """One call of the table of a rule.

    Attributes:
        row: What the reader may see of the call, as in the other lists.
        alone: What the rule alone would have done.
        happened: The row with the decision as the cell shows it.
        plain: Whether the decision shows with no emphasis, which goes only to the
            opposite of the rule.
    """

    row: ToolRow
    alone: str
    happened: ToolRow
    plain: bool


def _notes(trial: TrialPage) -> list[str]:
    """Return the sentences on what the numbers and the table hold."""
    notes = []
    if trial.counts is None:
        notes.append(no_numbers_sentence())
        notes.append(
            gettext(
                "reststroke looked only at the newest %(newest)s calls to this "
                "tool during the trial. The table shows those that the rule "
                "matched or could not compare, and that you may open."
            )
            % {"newest": grouped(NEWEST_READ)}
        )
    else:
        if trial.only_open_calls:
            notes.append(
                gettext(
                    "The numbers and the table hold only the calls that you may open."
                )
            )
        if trial.counts.total is None:
            notes.append(no_total_sentence())
    if trial.personal and trial.counts is not None and trial.counts.total:
        notes.append(
            gettext(
                "The total counts the calls of every person to this tool, "
                "not only those that the rule covers."
            )
        )
    return notes


def _period(trial: TrialPage) -> str:
    """Return the sentence on when the rule was on trial, true also when it ended.

    The end that comes from the end date of the rule is the start of the day after,
    so the sentence gives the last moment before it.
    """
    start = time_text(trial.started_at)
    if not trial.ended:
        if trial.started_at > timezone.now():
            return gettext("On trial from %(start)s") % {"start": start}
        return gettext("On trial since %(start)s") % {"start": start}
    if trial.ended_at is None or trial.ended_at <= trial.started_at:
        return gettext("This trial has ended.")
    end = trial.ended_at
    if end == end_limit(trial.version):
        end -= timedelta(microseconds=1)
    return gettext("On trial from %(start)s to %(end)s") % {
        "start": start,
        "end": time_text(end),
    }


def _rows(reader: AbstractUser, trial: TrialPage) -> list[TrialRow]:
    """Return the rows of the table, from the calls of the page.

    A person who only writes the rules reads no decision maker and no reason of a
    call that they may not open: they read what happened, as a word.
    """
    calls: list[TrialCall] = list(trial.page)
    shown = tool_rows(
        [row.call for row in calls], {row.call.pk: row.access for row in calls}
    )
    decides = can_decide(reader, trial.tool)
    rows = []
    for call, row in zip(calls, shown, strict=True):
        happened = row
        if not decides and not call.may_open:
            happened = replace(row, by="", reason="", details="")
        if call.opposite:
            happened = replace(happened, decision=opposite_text(call.code), by="")
        elif row.waits:
            happened = replace(happened, decision=gettext("Not decided yet"))
        rows.append(
            TrialRow(
                row=row,
                alone=alone_text(call.code, trial.version),
                happened=happened,
                plain=not call.opposite,
            )
        )
    return rows


@login_required
@sign_in_bound
@require_http_methods(["GET", "HEAD"])
def rule_trial_page(request: HttpRequest, version_id: int) -> HttpResponse:
    """Show one rule on trial: its words, its numbers and the calls that it matched.

    The page is for a person who decides the tool or writes its rules. Any other
    reader, a version that is not on trial, and a trial that a person who only
    decides may open no call of, get the same not-found response
    (``read_trial()``). The rule stays readable after its deletion. A personal rule
    does not name its person.

    Args:
        request: The request of a logged-in person. ``page`` gives the page of
            ``ROWS_PER_PAGE`` calls, and a wrong value gives the nearest page.
        version_id: The pk of the version of the rule.
    """
    trial = read_trial(
        request.user, version_id, page=request.GET.get("page"), per_page=ROWS_PER_PAGE
    )
    if trial is None:
        return _not_found(request)
    name = tool_name(trial.tool)
    page: Page = trial.page
    notes = _notes(trial)
    return render(
        request,
        "reststroke/inbox/rule_trial.html",
        {
            "title": gettext("Rule on trial"),
            "page_title": gettext("Rule on trial, %(tool)s") % {"tool": name},
            "tool_name": name,
            "tool_url": reverse(FOLLOW_UP_TOOL, args=[trial.tool.pk]),
            "period": _period(trial),
            "ended": trial.ended,
            "what": tool_sentence(trial.tool),
            "sentence": rule_sentence(name, trial.version, trial.personal),
            "counts": (
                None
                if trial.counts is None
                else count_sentences(trial.version, trial.counts)
            ),
            "notes": notes,
            "rows": _rows(request.user, trial),
            "page": page,
            "tabs": inbox_tabs(
                request.user, FOLLOW_UP, len(decidable_calls(request.user))
            ),
        },
    )
