"""The statuses of the calls, and the changes between them.

This module is the only place that defines them. The models refuse, at each
save, a status change that the transitions below do not allow.
"""

from collections.abc import Mapping

from django.db import models
from django.utils.translation import pgettext_lazy

# For each status, the statuses that it can change to. The key None gives the
# statuses of a new row. A status that is not a key is final.
type Transitions = Mapping[str | None, frozenset[str]]


class TransitionNotAllowed(Exception):
    """A status change that the transitions of this module do not allow."""


class CallStatus(models.TextChoices):
    """The status of a call of an agent to a tool."""

    PENDING = "pending", pgettext_lazy("call status", "Pending")
    ACCEPTED = "accepted", pgettext_lazy("call status", "Accepted")
    FORWARDED = "forwarded", pgettext_lazy("call status", "Forwarded")
    REFUSED = "refused", pgettext_lazy("call status", "Refused")
    EXPIRED = "expired", pgettext_lazy("call status", "Expired")


# The calls that a person can still decide, or that the gate can still forward.
OPEN_STATUSES = (CallStatus.PENDING, CallStatus.ACCEPTED)

# The agent of the call is disabled. Its call is refused before the rules (#190).
AGENT_DISABLED = "agent_disabled"
# The agent got a new key after the call arrived, or the call carries the old
# key of an agent that has a new one (#266). The call is refused for good.
AGENT_KEY_CHANGED = "agent_key_changed"
# The requester left the list of the agent after the call arrived: the list no
# longer names them, as a person or through a group. The call is refused for good
# (#267).
REQUESTER_LEFT_LIST = "requester_left_list"

CALL_TRANSITIONS: Transitions = {
    # A rule answers at once (#18), or the call is refused at entry (#28).
    None: frozenset({CallStatus.PENDING, CallStatus.ACCEPTED, CallStatus.REFUSED}),
    # A person decides (#18), or the deadline passes (#39).
    CallStatus.PENDING: frozenset(
        {CallStatus.ACCEPTED, CallStatus.REFUSED, CallStatus.EXPIRED}
    ),
    # Passes the gate once, or waits again after a change (#32); right lost (#39).
    CallStatus.ACCEPTED: frozenset(
        {CallStatus.FORWARDED, CallStatus.PENDING, CallStatus.REFUSED}
    ),
}


def check_transition(transitions: Transitions, old: str | None, new: str) -> None:
    """Raise ``TransitionNotAllowed`` if ``transitions`` forbid ``old`` -> ``new``.

    ``old`` is None for a new row. A status that stays the same is no change.
    """
    if new != old and new not in transitions.get(old, frozenset()):
        raise TransitionNotAllowed(f"Status change not allowed: {old} -> {new}")
