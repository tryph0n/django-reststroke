"""The page of a call for its requester, who may not decide it.

It is made from a list of what it shows, and not from the page to decide with some
blocks taken out: ``RequestedCall`` names each value, and the template
``reststroke/inbox/requested.html`` gets nothing else about the call. So a value or a
block added to the page to decide does not show here, unless somebody adds it to this
module on purpose. The level, the rules, the approvals, the groups that may decide, the
texts of the agent and the other calls of the session stay out, because they tell which
calls pass, or can hold the calls of other persons.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db.models import prefetch_related_objects
from django.urls import reverse

from reststroke.models import Call
from reststroke.pages.call_steps import CallSteps, call_steps
from reststroke.pages.decision_view import (
    ArgumentRow,
    ArgumentRows,
    call_argument_rows,
    call_name,
    decisions_with_persons,
)
from reststroke.pages.refresh import requester_state_url
from reststroke.statuses import CallStatus
from reststroke.utils.characters import show_hidden, show_text


@dataclass(frozen=True)
class RequestedCall(ArgumentRows):
    """All that the page of the requester says of a call.

    Each text has its hidden characters shown as visible escapes.

    Attributes:
        number: The number of the call.
        status: The stored status, for the colour of the line at the top.
        what_it_does: The sentence of the tool, or "".
        tool_name: The server and the tool, as ``server/tool``.
        agent: The name of the agent.
        contact: The name of the contact group of the agent, or "".
        arrived_at: When the call arrived.
        message: The message that the agent passes on in the name of the requester.
        content_emptied_at: When the content was emptied, or None.
        argument_rows: The exact arguments (``call_argument_rows()``).
        steps: Where the call is, with its decision and its result, in the words for a
            person who decides nothing.
        pending: Whether the call waits for a decision.
        deadline: The deadline of the decision, or None.
        deadline_passed: Whether that deadline passed.
        succeeded: Whether the tool succeeded.
    """

    number: int
    status: str
    what_it_does: str
    tool_name: str
    agent: str
    contact: str
    arrived_at: datetime
    message: str
    content_emptied_at: datetime | None
    argument_rows: list[ArgumentRow]
    steps: CallSteps
    pending: bool
    deadline: datetime | None
    deadline_passed: bool
    succeeded: bool


def requested_call(call: Call, requester: AbstractUser) -> RequestedCall:
    """Return what the page of the requester says of the call.

    Args:
        call: The call, with its ``tool`` and its ``agent`` readable.
        requester: The requester of the call, who reads the page.
    """
    prefetch_related_objects([call], decisions_with_persons(), "audit_entries")
    contact = call.agent.contact
    return RequestedCall(
        number=call.pk,
        status=call.status,
        what_it_does=show_text(call.tool.what_it_does) if call.tool else "",
        tool_name=call_name(call),
        agent=show_hidden(call.agent.name),
        contact=show_hidden(contact.name) if contact else "",
        arrived_at=call.created_at,
        message=show_text(call.requester_message),
        content_emptied_at=call.content_emptied_at,
        argument_rows=call_argument_rows(call),
        steps=call_steps(call, requester, decides_nothing=True),
        pending=call.status == CallStatus.PENDING,
        deadline=call.deadline,
        deadline_passed=call.deadline_passed(),
        succeeded=call.outcome == Call.Outcome.SUCCEEDED,
    )


def requester_context(call: Call, requester: AbstractUser) -> dict[str, Any]:
    """Return what the template of the page reads, except the tabs of the inbox.

    The call itself is not in it, so that the template cannot read a field that
    ``RequestedCall`` does not name.

    Args:
        call: The call, with its ``tool`` and its ``agent`` readable.
        requester: The requester of the call, who reads the page.
    """
    return {
        "requested": requested_call(call, requester),
        "list_url": reverse("reststroke_inbox:follow_up_view", args=["mine"]),
        "page_url": reverse("reststroke_inbox:decision", args=[call.pk]),
        "state_url": requester_state_url(
            reverse("reststroke_inbox:state", args=[call.pk]), call
        ),
    }
