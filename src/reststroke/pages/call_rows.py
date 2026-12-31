"""The calls to decide, as the rows of a list."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta

from django.contrib.auth.models import AbstractUser
from django.db.models import prefetch_related_objects
from django.utils import timezone
from django.utils.translation import gettext, ngettext

from reststroke.calls.decisions import decisions_with_persons
from reststroke.models import Call
from reststroke.pages.chosen_kind import inbox_url
from reststroke.pages.decision_view import (
    ApprovalState,
    ListedValue,
    above_rights_mark,
    approval_state,
    call_sentence,
    listed_target,
    listed_value,
    sends_data_out_mark,
)
from reststroke.rules.in_force import requirements_now, rules_in_force
from reststroke.utils.characters import show_hidden

# A deadline nearer than this shows in bold.
SOON = timedelta(hours=1)


@dataclass(frozen=True)
class ListedCall:
    """One row of a list of calls that wait for a decision.

    Attributes:
        call: The call, with its agent, requester and tool already loaded.
        action: What the call does (``call_sentence()``).
        value: The main argument of the call, or None when it has none
            (``listed_value()``).
        described: Whether an administrator wrote a sentence for the tool or chose its
            main argument.
        marks: The text of each mark of the call, as on its page.
        approvals: How many of its approvals the call has, for a call that needs more
            than one, else "".
        requester: The user name of the requester in its visible form.
        agent: The name of the agent in its visible form.
        soon: Whether the call expires within ``SOON``, or its deadline has passed.
        url: The decision page of the call, with the chosen kind.
    """

    call: Call
    action: str
    value: ListedValue | None
    described: bool
    marks: list[str]
    approvals: str
    requester: str
    agent: str
    soon: bool
    url: str

    @property
    def flagged(self) -> bool:
        """Whether the column of the flags holds something."""
        return bool(self.marks or self.approvals)

    @property
    def target(self) -> ListedValue | None:
        """What the call acts on, when its main argument does not say it, or None.

        The page that refuses several calls shows it; the list does not.
        """
        return listed_target(self.call)


def _marks(call: Call) -> list[str]:
    marks = [gettext("May send data out")] if sends_data_out_mark(call) else []
    above_rights = above_rights_mark(call)
    return [*marks, above_rights] if above_rights else marks


def _approvals_text(approvals: ApprovalState | None) -> str:
    if approvals is None:
        return ""
    given = len(approvals.approvers)
    return ngettext(
        "%(given)s of %(needed)s approvals",
        "%(given)s of %(needed)s approvals",
        given,
    ) % {"given": given, "needed": approvals.needed}


def listed_calls(
    calls: Sequence[Call], reader: AbstractUser, kind: str = ""
) -> list[ListedCall]:
    """Return one row for each call, in the order of the calls.

    The number of queries does not grow with the number of calls.

    Args:
        calls: The calls, each with its tool, agent and requester loaded
            (``decidable_calls()``).
        reader: The person who reads the list.
        kind: The kind that the person chose (``chosen_kind()``), which the address
            of each call keeps.
    """
    prefetch_related_objects(calls, decisions_with_persons())
    rules = rules_in_force({call.tool_id for call in calls})
    limit = timezone.now() + SOON
    return [
        ListedCall(
            call=call,
            action=call_sentence(call),
            value=listed_value(call),
            described=bool(
                call.tool
                and (call.tool.what_it_does or call.tool.main_argument_in_force)
            ),
            marks=_marks(call),
            approvals=_approvals_text(
                approval_state(
                    call, reader, requirements_now(call, rules[call.tool_id])
                )
            ),
            requester=show_hidden(call.requester.get_username()),
            agent=show_hidden(call.agent.name),
            soon=call.deadline is not None and call.deadline < limit,
            url=inbox_url("decision", call, kind=kind),
        )
        for call in calls
    ]
