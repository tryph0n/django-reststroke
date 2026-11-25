"""The calls that wait for a person, kept in memory under a random handle."""

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class KeptCall:
    """The exact call that the agent made: tool server, tool, arguments, call id."""

    server: str
    tool: str
    arguments: dict[str, object]
    call: str


class PendingStore:
    """Keep calls by handle. A restart of the gate loses them."""

    def __init__(self) -> None:
        self._kept: dict[str, KeptCall] = {}

    def keep(self, kept: KeptCall) -> str:
        """Keep a call; return its new handle."""
        handle = uuid.uuid4().hex
        self._kept[handle] = kept
        return handle

    def take(self, handle: str) -> KeptCall | None:
        """Remove the handle and return its call, or None if it is unknown."""
        return self._kept.pop(handle, None)

    def put_back(self, handle: str, kept: KeptCall) -> None:
        """Keep a taken call again under the same handle."""
        self._kept[handle] = kept
