"""The MCP revisions that the gate accepts from an agent.

The gate accepts MCP 2025-11-25, which starts with ``initialize``, and MCP
2026-07-28, which carries the revision in each request. ``mcp`` also knows the
older revisions ``OLDER_REVISIONS``, and no test runs them (ADR-004).
``RevisionMiddleware`` is an ASGI middleware around the HTTP app of the gate:

- An ``initialize`` that offers an older revision gets ``SESSION_REVISION``: the
  middleware changes the offered revision before the library reads it, so the
  answer and the session of the library agree.
- A request whose ``MCP-Protocol-Version`` header names an older revision gets
  ``400 Bad Request`` and reaches no tool server.

A request in the form of 2026-07-28 with an unknown revision is answered by
``mcp`` with ``UnsupportedProtocolVersionError`` (-32022), which a client that
speaks both forms needs: a plain 400 would make it treat the gate as a server
of the older form.
"""

import json
from collections.abc import Iterable

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

SESSION_REVISION = "2025-11-25"
OLDER_REVISIONS = frozenset({"2024-11-05", "2025-03-26", "2025-06-18"})
VERSION_HEADER = b"mcp-protocol-version"
INVALID_REQUEST = -32600  # The JSON-RPC 2.0 error code.
REVISION_REFUSED_TEXT = "The gate does not accept this MCP protocol version."


def header_revision(scope: Scope) -> str | None:
    """Return the value of the ``MCP-Protocol-Version`` header, if any."""
    for name, value in scope["headers"]:
        if name == VERSION_HEADER:
            return value.decode("latin-1")
    return None


def with_session_revision(body: bytes) -> bytes:
    """Return ``body`` with an older offered revision of ``initialize`` replaced.

    Any other body is returned as it is.
    """
    try:
        message = json.loads(body)
    except ValueError:
        return body
    if not isinstance(message, dict) or message.get("method") != "initialize":
        return body
    params = message.get("params")
    if not isinstance(params, dict) or params.get("protocolVersion") not in (
        OLDER_REVISIONS
    ):
        return body
    params["protocolVersion"] = SESSION_REVISION
    return json.dumps(message).encode()


async def read_body(receive: Receive) -> bytes:
    """Read the whole request body."""
    chunks = []
    more = True
    while more:
        message = await receive()
        if message["type"] != "http.request":
            break
        chunks.append(message.get("body", b""))
        more = message.get("more_body", False)
    return b"".join(chunks)


class RevisionMiddleware:
    """Apply the rules of ``revisions`` to each HTTP request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Refuse or rewrite a request, then pass it to the app."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if header_revision(scope) in OLDER_REVISIONS:
            response = JSONResponse(
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {
                        "code": INVALID_REQUEST,
                        "message": REVISION_REFUSED_TEXT,
                    },
                },
                status_code=400,
            )
            await response(scope, receive, send)
            return
        if scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        body = with_session_revision(await read_body(receive))
        scope = {**scope, "headers": replace_length(scope["headers"], len(body))}
        sent = False

        async def replay() -> Message:
            nonlocal sent
            if sent:
                return await receive()
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}

        await self.app(scope, replay, send)


def replace_length(
    headers: Iterable[tuple[bytes, bytes]], length: int
) -> list[tuple[bytes, bytes]]:
    """Return ``headers`` with the ``content-length`` set to ``length``."""
    kept = [(name, value) for name, value in headers if name != b"content-length"]
    return [*kept, (b"content-length", str(length).encode())]
