"""The refresh of a page of a call that a person keeps open.

The script ``reststroke/refresh.js`` asks a state URL again and again while the page
is open. The answer is JSON: the status of the call, plain texts to show, and the
decisions that the page can still offer. Every rule is here, on the server: the
script only puts the texts in their place. The reasons are in ADR-008.

There are two answers. ``refresh_answer()`` is for a person who may decide the call,
``requester_answer()`` for a requester who may not. Each has its own state URL, and the
second one names each value that it gives, so that a value added to the first one does
not reach a requester.
"""

from collections.abc import Mapping
from datetime import datetime
from typing import NamedTuple

from django.contrib.auth.models import AbstractUser
from django.db.models import prefetch_related_objects
from django.http import HttpRequest, JsonResponse
from django.utils import timezone
from django.utils.http import urlencode
from django.utils.translation import gettext

from reststroke.calls.arrivals import refusals_of
from reststroke.calls.decisions import (
    ALREADY_DECIDED,
    acceptance_blocker,
    closing_decision,
    decisions_with_persons,
)
from reststroke.models import Call, Decision
from reststroke.pages.decision_messages import DECISION_MESSAGES
from reststroke.pages.decision_view import (
    ApprovalState,
    DecisionView,
    approval_lines,
    approval_state,
    approvals_missing,
    decided_by_text,
    hour_text,
    time_text,
)
from reststroke.pages.reasons import page_reason
from reststroke.rules.in_force import requirements_now
from reststroke.statuses import OPEN_STATUSES, CallStatus
from reststroke.utils.codes import DEADLINE_PASSED
from reststroke.utils.fingerprint import compute_fingerprint

_BOTH = (Decision.Outcome.ACCEPTED, Decision.Outcome.REFUSED)
_ONLY_REFUSED = (Decision.Outcome.REFUSED,)
# In the query of the state URL of a page with a field for a text.
_TYPED_TEXT = "typed_text"
# The same for the field of the copy, which a reload does not keep.
_COPY_TEXT = "copy_text"
# In the query of the state URL of the page of a requester, and of no other.
_REQUESTED = "requested"


class _Changes(NamedTuple):
    """What an open page learns: what changed, and what it can still do.

    Attributes:
        decisions: The outcomes that the page can still offer.
        notice: What changed, one sentence or fact on each line, "" for nothing.
        label: The status at the top of the page, "" when it does not change.
        short: The words in place of "You decide", "" when they do not change.
        content_changed: Whether the call waits with a content that the page does not
            show.
    """

    decisions: tuple[str, ...]
    notice: str = ""
    label: str = ""
    short: str = ""
    content_changed: bool = False


def _approvals_text(approvals: ApprovalState | None) -> str:
    """Return the state of the approvals as a page carries it in its state URL."""
    if approvals is None:
        return "0/1"
    return f"{len(approvals.approvers)}/{approvals.needed}"


def state_url(
    url: str,
    view: DecisionView,
    fingerprint: str,
    *,
    acceptance: str,
    typed_text: bool,
    copy_text: bool = False,
) -> str:
    """Return the URL that an open page asks, with what the page shows now.

    ``refresh_answer()`` compares these values with the call, so that the answer
    tells only what changed since the page loaded.

    Args:
        url: The state URL of the call, with no query.
        view: The decision view that the page shows.
        fingerprint: The fingerprint that the page sends with a decision.
        acceptance: What the page says of the acceptance: the code of
            ``acceptance_blocker()``, or "" when nothing stops the acceptance.
        typed_text: Whether the page has a field for a reason, which a page that
            reloads keeps, so that the answer tells what becomes of it.
        copy_text: Whether the page has the field of the copy, which a reload does
            not keep. So a page with both fields says that the reason is kept, and
            not "your text".
    """
    shown = {
        "fingerprint": fingerprint,
        "approvals": _approvals_text(view.approvals),
        "acceptance": acceptance,
    }
    if typed_text:
        shown[_TYPED_TEXT] = "1"
    if copy_text:
        shown[_COPY_TEXT] = "1"
    return f"{url}?{urlencode(shown)}"


def refresh_answer(request: HttpRequest, call: Call) -> JsonResponse:
    """Return the state of the call for a page that shows it. It only reads.

    The caller checks first that the person may decide the call: the answer holds the
    approvals and the rule that decided. ``requester_answer()`` is for a requester.

    The answer never holds the new fingerprint: a page that took it could send a
    decision on a content that the person did not read. A page whose fingerprint is
    not the one of the call now loses its two decisions, because ``decide()`` refuses
    both.

    Args:
        request: The request of a person who may decide the call. Its query holds
            what the page showed (``state_url()``).
        call: The call, as stored now.

    Returns:
        JSON with ``status`` (the status of the call), the texts ``label``,
        ``short`` and ``notice`` (see ``_Changes``: "" leaves what the page shows),
        ``decisions`` (the outcomes that the page can still offer),
        ``content_changed`` (True when the page can offer the new content),
        ``closed`` (True when the call does not wait any more) and ``final`` (True
        when the status of the call cannot change any more, so that the page stops
        asking).
    """
    closed = call.status != CallStatus.PENDING
    changes = (
        _closing(
            call,
            request.user,
            typed_text=_TYPED_TEXT in request.GET or _COPY_TEXT in request.GET,
        )
        if closed
        else _changes_while_waiting(call, request.user, request.GET)
    )
    return JsonResponse(
        {
            "status": call.status,
            **changes._asdict(),
            "closed": closed,
            "final": call.status not in OPEN_STATUSES,
        }
    )


def requester_state_url(url: str, call: Call) -> str:
    """Return the URL that the open page of a requester asks.

    It holds nothing of the approvals, and its mark of the content covers only what
    this page shows: a hash of the texts of the agent would let the requester check
    a guess of them.

    Args:
        url: The state URL of the call, with no query.
        call: The call that the page shows.
    """
    shown = {
        _REQUESTED: _requested_content(call),
        "late": "1" if call.deadline_passed() else "",
    }
    return f"{url}?{urlencode(shown)}"


def asks_for_requester(request: HttpRequest) -> bool:
    """Return whether the page of a requester asks, and not the page to decide."""
    return _REQUESTED in request.GET


def requester_answer(request: HttpRequest, call: Call) -> JsonResponse:
    """Return the state of the call for the page of its requester. It only reads.

    The caller checks first that the person is the requester, or may decide the call.
    The keys are those of ``refresh_answer()``, because one script reads both answers.
    ``decisions`` is always empty. A rule that decided is "a rule", and nothing tells
    of the approvals or of who may decide.

    Args:
        request: The request, whose query holds what the page showed
            (``requester_state_url()``). The page to decide asks this too, when its
            reader lost the right to decide since it loaded.
        call: The call, as stored now.
    """
    closed = call.status != CallStatus.PENDING
    changes = (
        _closing(
            call, request.user, typed_text=_TYPED_TEXT in request.GET, names_rule=False
        )
        if closed
        else _requested_while_waiting(call, request.GET)
    )
    return JsonResponse(
        {
            "status": call.status,
            "decisions": [],
            "notice": changes.notice,
            "label": changes.label,
            "short": changes.short,
            "content_changed": changes.content_changed,
            "closed": closed,
            "final": call.status not in OPEN_STATUSES,
        }
    )


def _requested_content(call: Call) -> str:
    """Return a mark of what the page of the requester shows of the content."""
    return compute_fingerprint(
        tool=call.tool_name,
        server=call.server_name,
        arguments=call.arguments,
        requester=str(call.requester_id),
        message=call.requester_message,
        justification="",
        evidence="",
        deadline=call.deadline,
    )


def _requested_while_waiting(call: Call, shown: Mapping[str, str]) -> _Changes:
    """Return what the page of the requester learns of a call that still waits."""
    if _REQUESTED not in shown:
        return _Changes(
            (),
            gettext("You may not decide this call any more. Load the page again."),
        )
    if shown[_REQUESTED] != _requested_content(call):
        return _Changes(
            (),
            gettext(
                "The content of this call changed while you were reading. Read it again."
            ),
            label=gettext("Content changed"),
            short=gettext("Content changed."),
            content_changed=True,
        )
    if call.deadline_passed() and not shown.get("late"):
        return _Changes(
            (),
            gettext("The deadline passed: the call will not go out."),
            label=_deadline_label(call),
            short=gettext("Deadline passed."),
        )
    return _Changes(())


def _content_changed_notice(reason_kept: bool, copy_asked: bool) -> str:
    """Return the notice of a change of content, true for each field of the page."""
    if reason_kept and copy_asked:
        return gettext(
            "The content of this call changed while you were reading. Read it "
            "again before you decide: the reason that you typed to refuse is kept."
        )
    if reason_kept:
        return gettext(
            "The content of this call changed while you were reading. Read "
            "it again before you decide: your text is kept."
        )
    return gettext(
        "The content of this call changed while you were reading. Read "
        "it again before you decide."
    )


def _changes_while_waiting(
    call: Call, reader: AbstractUser, shown: Mapping[str, str]
) -> _Changes:
    """Return what changed since the page loaded, for a call that still waits.

    ``shown`` holds what the page showed (``state_url()``).
    """
    fingerprint = call.compute_fingerprint()
    if shown.get("fingerprint") != fingerprint:
        return _Changes(
            (),
            _content_changed_notice(_TYPED_TEXT in shown, _COPY_TEXT in shown),
            label=gettext("Content changed"),
            short=gettext("Content changed."),
            content_changed=True,
        )
    blocker = acceptance_blocker(call, reader, fingerprint)
    decisions = _BOTH if blocker is None else _ONLY_REFUSED
    # What the page already says is not told.
    told = None if shown.get("acceptance") == blocker else blocker
    if told == DEADLINE_PASSED:
        return _Changes(
            decisions,
            gettext(
                "The deadline passed: the call will not go out. You can still refuse "
                "it with a reason."
            ),
            label=_deadline_label(call),
            short=gettext("Deadline passed."),
        )
    approvals = approval_state(call, reader, requirements_now(call))
    changed = _approval_changes(approvals, shown.get("approvals", ""))
    if told is None:
        return _Changes(decisions, "\n".join(changed))
    # The reader accepted the call in another window.
    lines = [str(DECISION_MESSAGES[told])]
    if approvals is not None and changed:
        lines += approval_lines(approvals)
    return _Changes(decisions, "\n".join(lines))


def _approval_changes(approvals: ApprovalState | None, shown: str) -> list[str]:
    """Return the lines on the approvals, [] when the page shows them as they are.

    Args:
        approvals: The approvals of the call now.
        shown: The text of the approvals that the page showed (``_approvals_text()``).
    """
    if approvals is None or shown == _approvals_text(approvals):
        return []
    # A decision is never removed, so another number of persons is one more approval.
    if approvals.approvers and shown.split("/")[0] != str(len(approvals.approvers)):
        return [
            gettext(
                "While you were reading, %(who)s gave their approval. %(n)s missing."
            )
            % {"who": approvals.approvers[-1], "n": approvals_missing(approvals)}
        ]
    return approval_lines(approvals)


def _closing(
    call: Call, reader: AbstractUser, *, typed_text: bool, names_rule: bool = True
) -> _Changes:
    """Return what an open page learns of a call that waits no more."""
    if call.status == CallStatus.EXPIRED:
        return _Changes(
            (),
            gettext("While you were reading, this call expired. It will not go out."),
            label=str(call.get_status_display()),
            short=gettext("Expired."),
        )
    label, notice = _decided(call, reader, names_rule=names_rule)
    if typed_text:
        notice = f"{notice} {gettext('Your text is not sent.')}"
    return _Changes((), notice, label=label, short=gettext("Already decided."))


def _decided(call: Call, reader: AbstractUser, *, names_rule: bool) -> tuple[str, str]:
    """Return the status at the top and the notice of a call that somebody decided."""
    # An accepted call is not final, so its page asks this every 2 s: one read of
    # the decisions, whatever the number of approvers.
    prefetch_related_objects([call], decisions_with_persons())
    closing = closing_decision(call)
    if closing is not None:
        who = {"who": decided_by_text(closing, reader, names_rule=names_rule)}
        if closing.outcome == Decision.Outcome.REFUSED:
            return _refused_label(closing.decided_at), gettext(
                "While you were reading, %(who)s refused this call."
            ) % who
        label = _with_time(
            closing.decided_at,
            gettext("Accepted at %(time)s"),
            gettext("Accepted on %(date)s"),
        )
        return label, gettext(
            "While you were reading, %(who)s accepted this call."
        ) % who
    refusal = refusals_of([call]).get(call.pk)
    if refusal is None:
        # The audit entry that said when and why is gone.
        return str(call.get_status_display()), str(DECISION_MESSAGES[ALREADY_DECIDED])
    code, moment = refusal
    emptied = call.content_emptied_at is not None
    reason = page_reason(None, code, emptied, may_open=True)
    return _refused_label(moment), gettext(
        "While you were reading, reststroke refused this call: %(reason)s."
    ) % {"reason": reason[:1].lower() + reason[1:]}


def _deadline_label(call: Call) -> str:
    return _with_time(
        call.deadline,
        gettext("Deadline passed at %(time)s"),
        gettext("Deadline passed on %(date)s"),
    )


def _refused_label(moment: datetime) -> str:
    return _with_time(
        moment, gettext("Refused at %(time)s"), gettext("Refused on %(date)s")
    )


def _with_time(moment: datetime, today: str, another_day: str) -> str:
    """Return the text of the day with its time in it.

    Args:
        moment: The time to tell.
        today: The text when it is today, with ``%(time)s``.
        another_day: The text for any other day, with ``%(date)s``: a page can stay
            open after midnight.
    """
    now = timezone.now()
    return (
        today % {"time": hour_text(moment, now)}
        if timezone.localdate(moment) == timezone.localdate(now)
        else another_day % {"date": time_text(moment)}
    )
