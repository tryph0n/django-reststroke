"""What a person decided today, for the page that shows when no call waits."""

from dataclasses import dataclass

from django.contrib.auth.models import AbstractUser
from django.utils import timezone
from django.utils.translation import pgettext

from reststroke.models import Call, Decision
from reststroke.pages.call_steps import tool_text
from reststroke.pages.chosen_kind import inbox_url
from reststroke.pages.decision_view import ListedValue, call_sentence, listed_value
from reststroke.pages.reasons import person_reason, split_reason
from reststroke.rights import call_access, opens_in_inbox
from reststroke.utils.characters import show_hidden
from reststroke.utils.days import midnight_of


@dataclass(frozen=True)
class DecidedToday:
    """One call that a person decided today.

    Attributes:
        action: What the call does (``call_sentence()``), or only the server and the
            name of its tool when its page does not open for the person any more.
        value: The main argument (``listed_value()``); None when the call has none,
            or when its page does not open.
        decision: What the person decided.
        reason: The title of the reason of a refusal, "" for an acceptance or when
            the page of the call does not open.
        details: The words that the person added to the reason, else "".
        tool: What the tool did (``tool_text()``).
        failed: Whether the tool failed.
        url: The page of the call, "" when it does not open.
    """

    action: str
    value: ListedValue | None
    decision: str
    reason: str
    details: str
    tool: str
    failed: bool
    url: str


def decided_today(user: AbstractUser) -> list[DecidedToday]:
    """Return the calls that the user decided since midnight, the newest first.

    Midnight is the one of the current time zone, in which the pages show their dates.
    A call that the user decided twice gives one row, with the last decision. The page
    of a call opens while the user may decide it, or when it names them as the
    requester (``opens_in_inbox()``), so any other call shows neither its values nor
    the words of the refusal, which can repeat them. The number of queries does not
    grow with the number of decisions.

    Args:
        user: The person who reads the page.
    """
    midnight = midnight_of(timezone.localdate(), timezone.get_current_timezone())
    last: dict[int, Decision] = {}
    for decision in (
        Decision.objects.filter(decided_by=user, decided_at__gte=midnight)
        .select_related("call__tool")
        .order_by("-decided_at", "-pk")
    ):
        last.setdefault(decision.call_id, decision)
    access = call_access(user, [decision.call for decision in last.values()])
    return [
        _row(decision, opens=opens_in_inbox(access[pk]))
        for pk, decision in last.items()
    ]


def _row(decision: Decision, *, opens: bool) -> DecidedToday:
    call = decision.call
    refused = decision.outcome == Decision.Outcome.REFUSED
    reason, details = "", ""
    if refused and opens:
        reason, details = split_reason(
            person_reason(decision, call.content_emptied_at is not None)
        )
    return DecidedToday(
        action=(
            call_sentence(call)
            if opens
            else show_hidden(f"{call.server_name}/{call.tool_name}")
        ),
        value=listed_value(call) if opens else None,
        decision=(
            pgettext("call status", "Refused")
            if refused
            else pgettext("call status", "Accepted")
        ),
        reason=reason,
        details=details,
        tool=tool_text(call),
        failed=call.outcome == Call.Outcome.FAILED,
        url=inbox_url("decision", call) if opens else "",
    )
