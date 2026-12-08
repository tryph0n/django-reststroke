"""The calls that wait for a person, kept in memory under a random handle.

A handle lives until the deadline of its call, which reststroke gives in each
"pending" answer (ADR-004). The store drops each handle past its deadline when
it keeps or takes a call, so the memory of a dropped handle is freed even if
the agent never comes back. A handle ends with its deadline in whole seconds
since the epoch: after the drop, a come back can still say that the call
expired, and the store keeps nothing for the dropped handle.
"""

import hmac
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from reststroke.utils.keys import key_hash
from reststroke.utils.text import has_unstorable

_HANDLE = re.compile(r"[0-9a-f]{32}-([0-9]{1,12})")


def now() -> datetime:
    """Return the time of the gate, aware, in UTC."""
    return datetime.now(UTC)


def is_past(deadline: datetime) -> bool:
    """Return whether the deadline is now or in the past, as reststroke counts it."""
    return deadline <= now()


def handle_expired(handle: str) -> bool:
    """Return whether ``handle`` has the form of a handle with a past deadline."""
    match = _HANDLE.fullmatch(handle)
    return match is not None and int(match[1]) <= now().timestamp()


@dataclass(frozen=True)
class KeptCall:
    """The exact call that the agent made, with the deadline of reststroke.

    The fields are the tool server, the tool, the arguments, the call id, the
    deadline (an aware datetime in UTC) and the hash of the key of the agent
    that sent the call: only that agent may come back for it (#191).

    In sign-in mode, ``user`` is the pair ``iss`` and ``sub`` of the token of the
    call: only that user may come back for it. The pair is kept, not the token,
    because a call can wait up to a day and the agent program refreshes its
    token meanwhile. Without sign-in, ``user`` is None.
    """

    server: str
    tool: str
    arguments: dict[str, object]
    call: str
    deadline: datetime
    agent_key_hash: str
    user: tuple[str, str] | None = None


@dataclass(frozen=True)
class InUse:
    """The call of a handle that another come back holds, for the right agent."""

    kept: KeptCall


class PendingStore:
    """Keep calls by handle until their deadline. A restart of the gate loses them.

    A come back takes a handle: the call stays in the store, marked in use, until
    that come back ends it with ``put_back`` or ``finish``.
    """

    def __init__(self) -> None:
        self._kept: dict[str, KeptCall] = {}
        self._in_use: set[str] = set()

    def _drop_past(self) -> None:
        past = [handle for handle, kept in self._kept.items() if is_past(kept.deadline)]
        for handle in past:
            del self._kept[handle]
            self._in_use.discard(handle)

    def keep(self, kept: KeptCall) -> str | None:
        """Keep a call; return its new handle, or None if its deadline has passed."""
        self._drop_past()
        if is_past(kept.deadline):
            return None
        handle = f"{uuid.uuid4().hex}-{int(kept.deadline.timestamp())}"
        self._kept[handle] = kept
        return handle

    def take(
        self, handle: str, agent_key: str, user: tuple[str, str] | None = None
    ) -> KeptCall | InUse | None:
        """Mark the handle in use and return its call, or None if it is not kept.

        A come back that takes a handle already in use gets ``InUse`` and changes
        nothing: the first come back still owns the handle. A key other than the
        key of the agent that sent the call gives None and changes nothing, so a
        holder of the handle cannot use it up or learn that it is in use. A key
        that cannot be encoded (U+0000 or a surrogate code point) is such a key:
        no key that reststroke makes has one, and the hash is not tried on it.
        The same holds for a ``user`` other than the user of the call: all the
        users of one agent program share its key, so the key alone does not say
        who may take the call. The check comes before the check of a handle in
        use, so another user never learns that the call is held.
        """
        self._drop_past()
        kept = self._kept.get(handle)
        if (
            kept is None
            or has_unstorable(agent_key)
            or not hmac.compare_digest(kept.agent_key_hash, key_hash(agent_key))
            or kept.user != user
        ):
            return None
        if handle in self._in_use:
            return InUse(kept)
        self._in_use.add(handle)
        return kept

    def put_back(self, handle: str, kept: KeptCall) -> str | None:
        """Free a taken handle so that it can be taken again; None past its deadline."""
        self._in_use.discard(handle)
        if is_past(kept.deadline):
            self._kept.pop(handle, None)
            return None
        self._kept[handle] = kept
        return handle

    def finish(self, handle: str) -> None:
        """Remove a handle that is still in use: its come back used it up."""
        if handle in self._in_use:
            self._in_use.discard(handle)
            self._kept.pop(handle, None)
