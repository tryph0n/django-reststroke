"""The MCP revisions that the gate accepts from an agent.

The gate accepts MCP 2025-11-25, which starts with ``initialize``, and MCP
2026-07-28, which carries the revision in each request: ``ACCEPTED_REVISIONS``,
which each check uses, so that the lists of ``mcp`` decide nothing (ADR-004).
``LINK_REVISIONS`` holds the values of ``mcp_revision``, the key that sets what
the gate speaks to a tool server (``reststroke.gate.config``).
``RevisionMiddleware`` is an ASGI middleware around the HTTP app of the gate:

- A request whose ``MCP-Protocol-Version`` header names another revision gets
  ``UnsupportedProtocolVersionError`` (-32022, HTTP 400) with ``supported``
  equal to ``[MODERN_REVISION]``, and reaches no tool server. A plain 400 would
  make a client that speaks both forms treat the gate as a server of the older
  form.
- An ``initialize`` that offers another revision offers ``SESSION_REVISION``
  instead: the middleware changes the request before the library reads it,
  because the library takes the revision of the session from the request. If
  the written body is over ``BODY_LIMIT``, the middleware answers 413 itself.

A body that the middleware cannot use passes on unchanged, so that the library
gives its own answer: a body over ``BODY_LIMIT``, a body that is not JSON, or
an offered revision that is not a string.
"""

import json
from collections import deque
from collections.abc import Awaitable, Callable, Iterable, MutableMapping
from typing import Any

type Message = MutableMapping[str, Any]
type Scope = MutableMapping[str, Any]
type Receive = Callable[[], Awaitable[Message]]
type Send = Callable[[Message], Awaitable[None]]
type ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]
type Headers = Iterable[tuple[bytes, bytes]]

SESSION_REVISION = "2025-11-25"
MODERN_REVISION = "2026-07-28"
ACCEPTED_REVISIONS = (SESSION_REVISION, MODERN_REVISION)
# What the gate may speak to a tool server. It is its own list: a revision that
# the gate accepts from an agent is not for that reason one that it speaks to a
# tool server.
LINK_REVISIONS = (SESSION_REVISION, MODERN_REVISION)
# The body limit of mcp 2.3.0 (DEFAULT_MAX_REQUEST_BODY_SIZE in
# mcp/server/transport_security.py), which FastMCP 4.2.11 does not change.
BODY_LIMIT = 4 * 1024 * 1024
VERSION_HEADER = b"mcp-protocol-version"
UNSUPPORTED_PROTOCOL_VERSION = -32022  # The MCP 2026-07-28 error code.


def refused_revision(headers: Headers) -> str | None:
    """Return the first ``MCP-Protocol-Version`` value outside the list, if any."""
    for name, value in headers:
        if name == VERSION_HEADER and value.decode("latin-1") not in ACCEPTED_REVISIONS:
            return value.decode("latin-1")
    return None


async def refuse(send: Send, revision: str) -> None:
    """Send the ``UnsupportedProtocolVersionError`` for ``revision``.

    The header check runs before the body is read, so the id is not known.
    """
    error = {
        "code": UNSUPPORTED_PROTOCOL_VERSION,
        "message": "Unsupported protocol version",
        "data": {"supported": [MODERN_REVISION], "requested": revision},
    }
    body = json.dumps({"jsonrpc": "2.0", "id": None, "error": error}).encode()
    headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode()),
    ]
    await send({"type": "http.response.start", "status": 400, "headers": headers})
    await send({"type": "http.response.body", "body": body})


async def refuse_body(send: Send) -> None:
    """Send the answer of the library to a body over ``BODY_LIMIT``."""
    body = b"Request body too large"
    headers = [
        (b"content-type", b"text/plain; charset=utf-8"),
        (b"content-length", str(len(body)).encode()),
    ]
    await send({"type": "http.response.start", "status": 413, "headers": headers})
    await send({"type": "http.response.body", "body": body})


def over_limit(headers: Headers) -> bool:
    """Return whether the ``Content-Length`` header is over ``BODY_LIMIT``."""
    for name, value in headers:
        if name == b"content-length":
            try:
                return int(value) > BODY_LIMIT
            except ValueError:
                return False
    return False


def written(message: Any) -> bytes:
    """Return ``message`` as compact JSON, with text outside ASCII kept as UTF-8.

    The escape form of ``json.dumps`` takes 6 bytes for a character that UTF-8
    writes in 2, so it could grow a body over ``BODY_LIMIT``. A lone surrogate,
    which ``json.loads`` accepts, has no UTF-8 form: the escape form writes it.
    """
    try:
        return json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode()
    except UnicodeEncodeError:
        return json.dumps(message, separators=(",", ":")).encode()


def rewritten_initialize(body: bytes) -> bytes | None:
    """Return ``body`` offering ``SESSION_REVISION``, or None to keep it.

    Only an ``initialize`` that offers another revision, as a string, changes.
    """
    try:
        message = json.loads(body)
        params = message.get("params") if isinstance(message, dict) else None
        if (
            not isinstance(params, dict)
            or message.get("method") != "initialize"
            or not isinstance(params.get("protocolVersion"), str)
            or params["protocolVersion"] == SESSION_REVISION
        ):
            return None
        params["protocolVersion"] = SESSION_REVISION
        return written(message)
    except (ValueError, RecursionError):
        # A long integer raises ValueError, a deep nesting RecursionError.
        return None


async def read_within_limit(receive: Receive) -> tuple[list[Message], bool]:
    """Read the request until its body ends or passes ``BODY_LIMIT``.

    Return the messages read, and whether they hold the whole body.
    """
    messages = []
    size = 0
    while True:
        message = await receive()
        messages.append(message)
        if message["type"] != "http.request":
            return messages, False
        size += len(message.get("body", b""))
        if size > BODY_LIMIT:
            return messages, False
        if not message.get("more_body", False):
            return messages, True


def with_session_revision(
    scope: Scope, messages: list[Message]
) -> tuple[Scope, list[Message]] | None:
    """Return the request with its ``initialize`` offering ``SESSION_REVISION``.

    Any other request is returned as it is. Return None when the written body
    is over ``BODY_LIMIT``: it must not pass as sent, because the library would
    then open a session on the offered revision.
    """
    body = rewritten_initialize(b"".join(m.get("body", b"") for m in messages))
    if body is None:
        return scope, messages
    if len(body) > BODY_LIMIT:
        return None
    headers = [(n, v) for n, v in scope["headers"] if n != b"content-length"]
    headers.append((b"content-length", str(len(body)).encode()))
    message = {"type": "http.request", "body": body, "more_body": False}
    return {**scope, "headers": headers}, [message]


def replay(messages: list[Message], receive: Receive) -> Receive:
    """Return a ``receive`` that gives ``messages``, then the next messages."""
    waiting = deque(messages)

    async def next_message() -> Message:
        if waiting:
            return waiting.popleft()
        return await receive()

    return next_message


class RevisionMiddleware:
    """Apply the rules of ``revisions`` to each HTTP request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Refuse or rewrite a request, then pass it to the app."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        revision = refused_revision(scope["headers"])
        if revision is not None:
            await refuse(send, revision)
            return
        if scope["method"] != "POST" or over_limit(scope["headers"]):
            await self.app(scope, receive, send)
            return
        messages, whole = await read_within_limit(receive)
        if whole:
            request = with_session_revision(scope, messages)
            if request is None:
                await refuse_body(send)
                return
            scope, messages = request
        await self.app(scope, replay(messages, receive), send)
