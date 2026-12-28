"""The MCP server of the gate: one proxy for each tool server.

The gate speaks one revision to each tool server, on both paths and for the
tool list, whatever the revision of the agent: the key ``mcp_revision`` of the
table of the server, 2025-11-25 with no key (``LINK_MODES``). It never changes
the revision by itself, and never tries the other one after a failure, because a
change can put tools to review and a person decides when. One function,
``tool_client``, gives the client of both paths, so a rule of the link holds on
each. It offers a tool server no sampling, elicitation or roots: the
clients declare none, so a tool server that asks gets an error and the agent
never sees the request. Each accepted call goes out once, with no input response
and no request state, and only a final result counts (``_OneSendSession``): on a
2026-07-28 link, any other result gives ``forward_failed`` and no outcome. The
gate follows no redirect of a tool server, because the library would send the
call again. It does not check the output schema of a result: the tool ran, so
the outcome is ``succeeded``.

The session start announces only what the gate serves (``AnnouncementMiddleware``):
the capability ``tools``, with no sub-capability, and no extension. The gate
passes no log message of a tool server and sends it no ``logging/setLevel``.

The agent sees the tools as ``<server>_<tool>``. Each call carries its agent
fields in the ``_meta`` of ``tools/call``, under the keys ``META_PREFIX`` plus
the field name; the field ``agent_key`` is the key of the agent, which tells
reststroke which agent calls. The gate asks reststroke for the answer.
On "yes" it asks reststroke to forward the call, and it sends the call to the
tool only on a "yes" to that request. That "yes" carries the requester that
reststroke recorded and the stable identifier of the call, and the gate gives
them to the tool in the ``_meta`` keys ``REQUESTER_KEY`` and ``STABLE_ID_KEY``:
a tool that keeps the identifiers that it ran drops a repeat. A "yes"
with no requester or no identifier gives the agent ``no_answer`` and the tool
nothing. No other ``_meta`` value of the agent reaches the tool.
When the tool answers, the gate reports the outcome to
reststroke: "failed" for a tool error, else "succeeded". On "pending"
the agent gets a handle and the deadline of the handle, and it comes back with
the tool ``reststroke-answer``, with its key in the same ``_meta`` key. The gate
keeps nothing for the waiting call: the handle is sealed with the secret of the
gate (``reststroke.gate.handle``) and holds the call id, the owner, a digest of
the content of the call and the deadline. The gate gives the call only to the
agent whose key sent it. A handle lives until that deadline. At
the come back, the gate runs only the server, the tool and the arguments whose
digest equals the digest of the handle.

In sign-in mode, the token of the request names the person: the arrival
gets ``requester`` from the claim ``requester_claim`` of the token and
``requester_proven: true``, whatever the ``_meta`` says, and a handle is bound
to the pair ``iss`` and ``sub`` of the token as well as to the key. A call or a
come back with no checked token is refused before any arrival and any handle.

On each ``tools/list``, the gate reports the tools that each tool server serves
to reststroke, which stores their definitions: a changed definition makes its
tool to review. When reststroke does not store them, the list leaves the
tools of that server out, so an agent never sees a definition that reststroke
did not get. After a report that reststroke refuses (400, 413, 415 or 422), the gate
sends a notice, so that reststroke forgets the definitions of the tools of that
server.

Each tool server is open or closed. It is closed at start and while a
list and its report run, and it opens only when reststroke stores the report.
A call to a closed tool server first lists it; if it stays closed, the call is
refused with ``no_answer`` before its arrival. The FastMCP ``Client`` lists the
tools only after the result of a call, and the proxy of the gate lists a tool
server with no middleware, so without this a call by name could reach
reststroke with no stored report.
"""

import asyncio
import contextlib
import dataclasses
import hmac
import json
import logging
from collections.abc import Mapping, Sequence
from datetime import datetime
from importlib.metadata import version
from typing import Any

import fastmcp
import httpx2
from fastmcp import Context, FastMCP
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.exceptions import McpError, ToolError
from fastmcp.server import create_proxy
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext

# Private on purpose: the proxy filters the _meta of a result at the arrival,
# and this one filter serves both paths. The test of the come-back _meta fails if
# FastMCP changes it. ``_as_sent`` relies on its default identity "proxy", as
# ``create_proxy`` does.
from fastmcp.server.providers.proxy import ProxyClient, _forwardable_server_meta
from fastmcp.tools.base import RawStructuredToolResult, Tool, ToolResult
from fastmcp.utilities.json_schema import is_object_schema
from mcp.server.context import ServerRequestContext
from mcp.types import (
    CallToolResult,
    DiscoverResult,
    InitializeResult,
    ServerCapabilities,
    ToolsCapability,
)

from reststroke.gate.client import (
    FAILED,
    NO_ANSWER,
    SUCCEEDED,
    Content,
    ToolsNotStored,
    ask_answer,
    ask_forward,
    report_outcome,
    report_refused,
    report_tools,
    send_call,
)
from reststroke.gate.config import GateConfig, ToolServer
from reststroke.gate.handle import (
    OpenedHandle,
    content_digest,
    handle_deadline,
    is_past,
    open_handle,
    owner_digest,
    seal,
)
from reststroke.gate.names import ANSWER_TOOL, META_PREFIX
from reststroke.gate.revisions import (
    LINK_REVISIONS,
    MODERN_REVISION,
    SESSION_REVISION,
)
from reststroke.gate.sign_in import sign_in_provider, signed_in
from reststroke.utils.keys import key_hash
from reststroke.utils.log_fields import (
    Event,
    log_fields,
)
from reststroke.utils.text import has_unstorable

logger = logging.getLogger(__name__)

# The FastMCP mode of each revision that the gate speaks to a tool server. Never
# "auto": it changes revision after an error, and the gate never does (ADR-004).
LINK_MODES = {
    revision: "legacy" if revision == SESSION_REVISION else revision
    for revision in LINK_REVISIONS
}

FINAL_RESULT = "complete"  # The result type of a final result (MCP 2026-07-28).


REQUESTER_KEY = META_PREFIX + "requester"

STABLE_ID_KEY = META_PREFIX + "stable_id"

REQUIRED_FIELDS = ("agent_key", "requester", "session_reference", "origin_reference")
OPTIONAL_FIELDS = ("requester_message", "justification", "evidence")

PASSED_REQUESTS = frozenset(
    {"initialize", "server/discover", "ping", "tools/list", "tools/call"}
)
REQUEST_REFUSED_TEXT = "The gate does not pass this request."
METHOD_NOT_FOUND = -32601  # The JSON-RPC 2.0 error code.
# The key of the ``_meta`` with which FastMCP lets a client choose a tool version.
VERSION_META_KEY = "fastmcp"

FORWARD_FAILED = "forward_failed"
# The deadline of the call has passed: the handle no longer works.
CALL_EXPIRED = "call_expired"
UNKNOWN_HANDLE = "unknown_handle"
# What reststroke gives for an accepted call is not what the handle covers.
CALL_CHANGED = "call_changed"
PENDING_NEXT = (
    f"Call {ANSWER_TOOL} with this handle later, before the deadline, to learn "
    "if a person accepted the call."
)


def announced_capabilities() -> ServerCapabilities:
    """Return what the gate announces: the tool list and the calls, nothing else.

    No ``listChanged``: the gate opens a new session to a tool server for each
    request, and drops each change notice that a tool server sends during one. In
    2026-07-28 it also refuses ``subscriptions/listen``.
    No ``logging``: the gate passes no log message.
    """
    return ServerCapabilities(tools=ToolsCapability())


def _http_client(
    headers: dict[str, str] | None = None,
    timeout: httpx2.Timeout | None = None,
    auth: httpx2.Auth | None = None,
    **options: Any,
) -> httpx2.AsyncClient:
    """Return the HTTP client toward a tool server: it follows no redirect.

    The MCP library sends the body of a request again to the new address of a
    307 or 308 on the same origin, up to ``max_redirects`` times, so an accepted
    call would go out twice. Apart from that, this is the client of the library
    (``create_mcp_http_client``): the same timeouts, and the other options that
    FastMCP gives are kept.
    """
    options["max_redirects"] = 0
    return httpx2.AsyncClient(
        headers=headers,
        timeout=timeout or httpx2.Timeout(30.0, read=300.0),
        auth=auth,
        **options,
    )


def tool_transport(server: ToolServer) -> StreamableHttpTransport:
    """Return the transport to a tool server; the only place that sends its key."""
    return StreamableHttpTransport(
        server.url,
        headers={"Authorization": f"Bearer {server.key}"},
        httpx_client_factory=_http_client,
    )


class NotFinalResult(Exception):
    """A tool server answered with a result that is not a final result."""


class RevisionMismatch(Exception):
    """A tool server agreed on a revision other than the one of its table."""


class _NamedRevision:
    """A mixin for a FastMCP client: it connects only at the revision it names.

    After the connect, the revision that the tool server agreed must be
    ``revision``, the ``mcp_revision`` of its table; else the session is closed
    and ``RevisionMismatch`` is raised, so a tool server that answers
    ``initialize`` with an older revision is never used. The check matters on a
    2025-11-25 link only: the library sets the revision of a 2026-07-28 link
    with no request, so it always holds there.
    """

    def __init__(self, *args: Any, revision: str, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.revision = revision

    async def __aenter__(self) -> Any:
        entered = await super().__aenter__()
        if self.protocol_version != self.revision:
            await super().__aexit__(None, None, None)
            raise RevisionMismatch
        return entered


class _TimeLimited:
    """A mixin for a FastMCP client: each operation of the gate has a time limit.

    An operation is the connect and then the list of the tools, or the connect
    and then the call; at the come back on a 2026-07-28 link it is the connect,
    the list of all the pages (``_list_before_call``) and the call. It ends at
    ``time_limit`` seconds from the start of the connect, with a
    ``TimeoutError``; with ``None`` nothing changes. This is the
    one place that bounds every operation toward a tool server, the lists that
    FastMCP runs itself to find a called tool included. The read timeout of
    the FastMCP 4.2.11 client cannot do it: it bounds each read, not
    the operation (the read limit of 300 s comes from ``_http_client``). Closing
    the session stays outside the limit: FastMCP waits for it up to its
    ``client_disconnect_timeout``.

    The connect and each list are bounded here. The call is bounded in
    ``_OneSendSession``, because the proxy of a 2026-07-28 link calls
    ``client.session.call_tool()`` and not ``call_tool_mcp()``.

    One deadline for one operation holds because the gate never connects the
    client that it gives the proxy, so the proxy opens a new copy of it
    (``Client.new()``) for each operation (FastMCP 4.2.11 reuses a connected
    client for every operation).
    """

    def __init__(self, *args: Any, time_limit: float | None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.time_limit = time_limit
        self._deadline: float | None = None

    async def __aenter__(self) -> Any:
        if self.time_limit is not None:
            self._deadline = asyncio.get_running_loop().time() + self.time_limit
        async with asyncio.timeout_at(self._deadline):
            return await super().__aenter__()

    async def list_tools_mcp(self, *args: Any, **kwargs: Any) -> Any:
        async with asyncio.timeout_at(self._deadline):
            return await super().list_tools_mcp(*args, **kwargs)


class _OneSendSession:
    """The session of a client toward a tool server, for one send of a call.

    On a 2026-07-28 link, a tool server may answer a call with ``input_required``
    and wait for the same call again, and the library or the proxy of FastMCP
    can send it again by itself, with the responses of the agent. The gate never
    does: its call goes out once, with no input response and no request state,
    ends at the deadline of the client, and counts only when its result type is
    ``complete``. On that link, any other result raises ``NotFinalResult``, so the
    caller reports no outcome, because the call may have run or not. A result
    with no type on that link is refused by the library. Every other method
    passes to the real session.
    """

    def __init__(self, session: Any, client: _TimeLimited) -> None:
        self._session = session
        self._client = client

    def __getattr__(self, name: str) -> Any:
        return getattr(self._session, name)

    async def call_tool(
        self, name: str, arguments: dict | None = None, **options: Any
    ) -> Any:
        """Send the call once and return its result, or raise at once."""
        options.pop("input_responses", None)
        options.pop("request_state", None)
        options["allow_input_required"] = False
        options["allow_claimed"] = False
        async with asyncio.timeout_at(self._client._deadline):
            result = await self._session.call_tool(name, arguments, **options)
        if result.result_type != FINAL_RESULT:
            raise NotFinalResult
        return result


class _OneSend:
    """A mixin for a FastMCP client: its ``session`` sends a call once."""

    @property
    def session(self) -> Any:
        """Return the session of the client, guarded by ``_OneSendSession``."""
        return _OneSendSession(super().session, self)


class ToolProxyClient(_NamedRevision, _TimeLimited, _OneSend, ProxyClient):
    """The client of the gate toward a tool server, for the proxy and the forward."""


async def _drop_log_message(message: Any) -> None:
    """Drop a log message of a tool server: its text can hold data of the call."""


def tool_client(server: ToolServer) -> ToolProxyClient:
    """Return the client toward ``server``: the one place of its options.

    The proxy of the arrival and the forward of the come back both use it, so
    that a rule of the link holds on both paths. Each option has its value on
    purpose, because the defaults of ``ProxyClient`` relay the agent to the tool
    server and back:

    - ``forward_incoming_headers=False``: no HTTP header of the agent reaches
      the tool server.
    - ``roots=None``, ``sampling_handler=None``, ``elicitation_handler=None``:
      the link declares none of them, so a tool server cannot ask the agent.
    - ``log_handler=_drop_log_message``: a log message of the tool server goes
      nowhere: not to the agent, and the gate does not log it, where ``None``
      would send it (the text can hold data of the call). The library under
      the gate still logs it at DEBUG, and a short extract of a malformed one
      at WARNING.
    - ``message_handler=None``: a change notice of a tool server stops at the
      gate, which announces no ``listChanged``.
    - ``progress_handler``: left at its default on purpose: the progress of the
      tool reaches the agent on both paths.
    """
    return ToolProxyClient(
        tool_transport(server),
        mode=LINK_MODES[server.mcp_revision],
        time_limit=server.time_limit,
        revision=server.mcp_revision,
        forward_incoming_headers=False,
        roots=None,
        sampling_handler=None,
        elicitation_handler=None,
        log_handler=_drop_log_message,
        message_handler=None,
    )


def _agent_field(meta: dict | None, field: str) -> str:
    """Return a required ``_meta`` field of the agent, or refuse as missing."""
    value = (meta or {}).get(META_PREFIX + field)
    if not isinstance(value, str) or not value:
        raise _refuse(error="missing_field", field=field)
    return value


def _refuse(**result: object) -> ToolError:
    return ToolError(json.dumps({"answer": "no", **result}))


def _pending(handle: str, deadline: datetime) -> ToolError:
    """Return the pending result: the handle and the deadline that it holds."""
    return ToolError(
        json.dumps(
            {
                "answer": "pending",
                "handle": handle,
                "deadline": handle_deadline(deadline).isoformat(),
                "next": PENDING_NEXT,
            }
        )
    )


def _owner(agent_key: str, user: tuple[str, str] | None) -> bytes:
    """Return the owner digest of a call: the agent key, in sign-in mode the user."""
    issuer, subject = user if user else (None, None)
    return owner_digest(
        agent_key_hash=key_hash(agent_key), issuer=issuer, subject=subject
    )


def _content(content: Content) -> bytes:
    return content_digest(
        server=content.server,
        tool=content.tool,
        arguments=content.arguments,
        requester=content.requester,
    )


def _new_handle(
    config: GateConfig,
    call_id: str,
    deadline: datetime,
    owner: bytes,
    content: Content,
) -> ToolError:
    """Return the pending result of a call, or the refusal when no handle fits.

    A deadline that has passed gives ``CALL_EXPIRED``. A call that the seal
    refuses (a call id or a deadline out of range) gives ``NO_ANSWER`` and no
    handle, because a handle that never opens would make the agent wait for
    nothing.
    """
    if is_past(deadline):
        return _refuse(error=CALL_EXPIRED)
    try:
        handle = seal(
            config.handle_secret,
            call_id=call_id,
            owner=owner,
            content=_content(content),
            deadline=deadline,
        )
    except ValueError as error:
        logger.warning(
            "the gate made no handle: code=bad_call (%s)",
            error,
            extra=log_fields(
                Event.HANDLE_NOT_MADE, call_id=call_id, reason_code="bad_call"
            ),
        )
        return _refuse(error=NO_ANSWER)
    return _pending(handle, deadline)


def _log_forward_failure(
    server_name: str, error: Exception, call_id: str, stable_id: str
) -> None:
    """Log the type of the fault of a failed forward, never its text.

    At the arrival, the proxy of FastMCP wraps each error of the tool run in a
    ``ToolError``; the line names the error under it, so both paths name the
    same fault. The text can hold the URL of the tool server.
    """
    if isinstance(error, ToolError) and error.__cause__ is not None:
        error = error.__cause__
    logger.warning(
        "forward to tool server %s failed: %s",
        server_name,
        type(error).__name__,
        extra=log_fields(
            Event.FORWARD_FAILED,
            call_id=call_id,
            stable_id=stable_id,
            server=server_name,
            error_type=type(error).__name__,
        ),
    )


class EntranceMiddleware:
    """Refuse and clean each request of the agent before any code of FastMCP runs.

    It sits first in the middleware list of the MCP library (``install_entrance``),
    ahead of the root dispatch of FastMCP, because FastMCP can read a request
    before its own middlewares: a ``resources/read`` that a middleware refuses
    still made the proxy list the tool servers, and a ``fastmcp`` key in the
    ``_meta`` of a call let the agent choose the version of a tool that the
    proxy asks for. One place holds both rules, for every method:

    - A request outside ``PASSED_REQUESTS`` is refused. The list is closed: a
      method that the gate does not name, such as a method of a later MCP
      version, is refused too. The notifications pass.
    - The key ``VERSION_META_KEY`` of the ``_meta`` is dropped, so the agent
      cannot choose the version of a tool. At the arrival, the proxy sends the
      highest version of its own last list of the tool server: the list that
      the gate reported while the cache of 300 seconds holds it, then a list
      that the proxy takes itself with no report. At the come back, the gate
      sends no version, so a FastMCP tool server runs its highest. Neither path
      sends the version that reststroke stored: a version that the tool server
      adds after the last report can run before reststroke stores it and a
      person reviews it.

    It keeps no state and sends nothing. A fault of its own refuses that request
    only: the session of the agent goes on.
    """

    async def __call__(self, ctx: ServerRequestContext, call_next: Any) -> Any:
        """Refuse the request, or pass it on with the version of the agent dropped."""
        if ctx.request_id is None:
            return await call_next(ctx)
        if ctx.method not in PASSED_REQUESTS:
            raise McpError(code=METHOD_NOT_FOUND, message=REQUEST_REFUSED_TEXT)
        try:
            cleaned = _without_version(ctx)
        except Exception:
            logger.exception(
                "the entrance could not read a request, refused",
                extra=log_fields(Event.REQUEST_UNREADABLE),
            )
            raise McpError(
                code=METHOD_NOT_FOUND, message=REQUEST_REFUSED_TEXT
            ) from None
        return await call_next(cleaned)


def _without_version(ctx: ServerRequestContext) -> ServerRequestContext:
    """Return ``ctx`` with the key ``VERSION_META_KEY`` out of its ``_meta``."""
    changes: dict[str, Any] = {}
    if isinstance(ctx.params, Mapping):
        meta = ctx.params.get("_meta")
        if isinstance(meta, Mapping) and VERSION_META_KEY in meta:
            changes["params"] = {
                **ctx.params,
                "_meta": {k: v for k, v in meta.items() if k != VERSION_META_KEY},
            }
    if isinstance(ctx.meta, Mapping) and VERSION_META_KEY in ctx.meta:
        changes["meta"] = {k: v for k, v in ctx.meta.items() if k != VERSION_META_KEY}
    return dataclasses.replace(ctx, **changes) if changes else ctx


def install_entrance(gate: FastMCP) -> None:
    """Put ``EntranceMiddleware`` first in the middleware list of the MCP library.

    The list is the private attribute ``_mcp_server`` of FastMCP, which the MCP
    library can change in a minor release: a missing attribute stops the start
    with an ``AttributeError``, so a gate never runs without the entrance.
    """
    gate._mcp_server.middleware.insert(0, EntranceMiddleware())


class AnnouncementMiddleware(Middleware):
    """Replace the capabilities that FastMCP announces at the session start.

    FastMCP announces the same features for any server: prompts, resources,
    logging, change notices and the MCP Apps extension. The gate refuses the
    requests that use them (``EntranceMiddleware``), so it announces none.
    The only revision of 2026-07-28 is the one that the gate accepts.
    """

    async def on_initialize(
        self,
        context: MiddlewareContext,
        call_next: CallNext,
    ) -> InitializeResult | None:
        """Give the 2025-11-25 answer the capabilities of the gate."""
        result = await call_next(context)
        if result is None:
            return None
        return result.model_copy(update={"capabilities": announced_capabilities()})

    async def on_discover(
        self,
        context: MiddlewareContext,
        call_next: CallNext,
    ) -> DiscoverResult:
        """Give the 2026-07-28 answer the capabilities and the one revision."""
        result = await call_next(context)
        if isinstance(result, dict):
            result = DiscoverResult.model_validate(result)
        return result.model_copy(
            update={
                "capabilities": announced_capabilities(),
                "supported_versions": [MODERN_REVISION],
            }
        )


class GateMiddleware(Middleware):
    """Ask reststroke before a call reaches the tool server ``server``.

    ``proxy`` is the proxy of that tool server, which runs this middleware.
    ``stored`` is true while the tool server is open: the last report of its
    tools is stored. One list and its report run at a time (``report_lock``).
    """

    def __init__(self, server: ToolServer, config: GateConfig, proxy: FastMCP) -> None:
        self.server = server
        self.server_name = server.name
        self.config = config
        self.proxy = proxy
        self.stored = False
        self.report_lock = asyncio.Lock()

    async def on_list_tools(
        self,
        context: MiddlewareContext,
        call_next: CallNext,
    ) -> Sequence[Tool]:
        """Report the served tools to reststroke, then give them to the list.

        The names have no namespace here: this middleware runs on the proxy of
        one tool server. When the report fails, this raises, and FastMCP leaves
        the tools of this server out of the list of the gate. After a refused
        report, it first sends the notice. The tool server is closed
        from the start of the list and opens only when the report is stored,
        so any other end, a cancel included, leaves it closed. A list that the
        tool server fails writes one line (``_log_list_failure``); the failure
        still raises.
        """
        async with self.report_lock:
            self.stored = False
            try:
                served = await call_next(context)
            except Exception:
                self._log_list_failure()
                raise
            definitions = [
                tool.to_mcp_tool().model_dump(
                    mode="json", by_alias=True, exclude_none=True
                )
                for tool in served
            ]
            try:
                await report_tools(self.config, self.server_name, definitions)
            except ToolsNotStored as error:
                if error.code:
                    await report_refused(self.config, self.server_name, error.code)
                raise
            self.stored = True
        return served

    def _log_list_failure(self) -> None:
        """Write one line for a list of the tool server that failed.

        Only the error -32022 names the revisions of a server, and an empty 400
        or a 503 look the same, so the line cannot tell a wrong revision from a
        server that is down, that refuses the key or that speaks only an older
        revision: it gives the value to try.
        It holds the name of the table, never a key, a URL or the text of an
        error.
        """
        revision = self.server.mcp_revision
        other = next(r for r in LINK_REVISIONS if r != revision)
        logger.warning(
            "tool server %s: its tool list failed over MCP %s. If the server "
            'speaks only %s, set mcp_revision = "%s" in [servers.%s] and restart '
            "the gate; the gate never changes the revision by itself, and a "
            "change can put tools to review. A server that is down, that "
            "refuses the key, that speaks only an older revision or that "
            "redirects gives the same line.",
            self.server_name,
            revision,
            other,
            other,
            self.server_name,
            extra=log_fields(
                Event.TOOL_LIST_FAILED, server=self.server_name, mcp_revision=revision
            ),
        )

    async def _open(self) -> bool:
        """List a closed tool server before a call; return True once it is open.

        The list runs this middleware, so it reports. This method does not hold
        ``report_lock`` around it: the lock has no owner, so the list would
        wait for it forever.
        """
        if not self.stored:
            try:
                await self.proxy.list_tools()
            # A failed list or report leaves the tool server closed; a cancel
            # of the agent goes up.
            except Exception as error:  # noqa: BLE001
                logger.warning(
                    "tool server %s is closed, call refused: %s",
                    self.server_name,
                    error
                    if isinstance(error, ToolsNotStored)
                    else type(error).__name__,
                    extra=log_fields(
                        Event.TOOL_SERVER_HELD_CLOSED,
                        server=self.server_name,
                        error_type=type(error).__name__,
                        reason_code=error.code or None
                        if isinstance(error, ToolsNotStored)
                        else None,
                    ),
                )
        return self.stored

    async def on_call_tool(
        self,
        context: MiddlewareContext,
        call_next: CallNext,
    ) -> ToolResult:
        """Forward the call on "yes"; otherwise raise the answer as a tool error."""
        request_context = context.fastmcp_context.request_context
        meta = request_context.meta
        if meta is None:
            meta = {}
        person = None
        if self.config.sign_in:
            person = signed_in(self.config.sign_in)
            if person is None:
                raise _refuse(error=NO_ANSWER)
        body: dict[str, object] = {}
        for field in REQUIRED_FIELDS:
            if person is None or field != "requester":
                body[field] = _agent_field(meta, field)
        if person:
            # The token names the person: the agent program cannot, and no
            # value of its _meta sets the proof.
            body["requester"] = person.requester
            body["requester_proven"] = True
        for field in OPTIONAL_FIELDS:
            value = meta.get(META_PREFIX + field)
            if isinstance(value, str):
                body[field] = value
        body["server"] = self.server_name
        body["tool"] = context.message.name
        arguments = context.message.arguments or {}
        body["arguments"] = arguments
        if not await self._open():
            raise _refuse(error=NO_ANSWER)
        answer = await send_call(self.config, body)
        call_id = answer.call
        if answer.answer == "yes":
            answer = await ask_forward(self.config, call_id)
        if answer.answer == "yes":
            if not answer.requester or not answer.stable_id:
                raise _refuse(error=NO_ANSWER)
            _check_requester(
                call_id,
                str(body["requester"]),
                answer.requester,
                stable_id=answer.stable_id,
            )
            meta.clear()
            meta[REQUESTER_KEY] = answer.requester
            meta[STABLE_ID_KEY] = answer.stable_id
            try:
                result = await call_next(context)
            except Exception as error:  # noqa: BLE001
                _log_forward_failure(self.server_name, error, call_id, answer.stable_id)
                raise _refuse(error=FORWARD_FAILED) from None
            await report_outcome(
                self.config,
                call_id,
                FAILED if result.is_error else SUCCEEDED,
                stable_id=answer.stable_id,
            )
            return result
        if answer.answer == "pending":
            owner = _owner(str(body["agent_key"]), person.user if person else None)
            content = Content(
                self.server_name,
                context.message.name,
                arguments,
                str(body["requester"]),
            )
            raise _new_handle(self.config, call_id, answer.deadline, owner, content)
        if answer.error:
            raise _refuse(error=NO_ANSWER)
        raise _refuse(reason=answer.reason)


def _check_requester(call_id: str, checked: str, given: str, *, stable_id: str) -> None:
    """Refuse a forward whose requester is not the one that the gate checked.

    The requester is part of the content that the handle covers, so another one
    means that the call changed. The tool gets nothing; the log names the call
    and no name.
    """
    if checked != given:
        logger.warning(
            "the forward of call %s names another requester than the one checked, "
            "so the gate runs nothing: code=%s",
            call_id,
            CALL_CHANGED,
            extra=log_fields(
                Event.REQUESTER_CHANGED,
                call_id=call_id,
                stable_id=stable_id,
                reason_code=CALL_CHANGED,
            ),
        )
        raise _refuse(error=CALL_CHANGED)


async def _list_before_call(client: ToolProxyClient, tool: str) -> dict | None:
    """List the tools before a come-back call, on a 2026-07-28 link only.

    It reads all the pages and returns the output schema of the called tool.

    The library builds the ``Mcp-Param-*`` header of a marked argument
    (``x-mcp-header``) from the list that the same client read before the call,
    and a tool server refuses a call without it. The come back has no such list,
    so it takes one on the connection of the call, inside the same time limit.
    The list goes to no one and reports nothing to reststroke. A tool that is
    not in it still gets its call, because a person accepted that call.

    Return the output schema of ``tool`` from that list, for ``_as_sent``; None
    when the tool has none, is not in the list, or the link is 2025-11-25, which
    takes no list.
    """
    if client.protocol_version != MODERN_REVISION:
        return None
    listed = await client.list_tools(cache_mode="bypass")
    return next((t.output_schema for t in listed if t.name == tool), None)


async def _forward(
    config: GateConfig,
    server: ToolServer,
    call_id: str,
    content: Content,
    requester: str,
    stable_id: str,
) -> ToolResult:
    """Send a call to its tool server, with no ``_meta`` of the agent.

    The ``_meta`` is ``REQUESTER_KEY``, the requester that reststroke
    recorded, ``STABLE_ID_KEY``, the stable identifier of the call, plus the
    keys that the link sets for itself, such as its own ``progressToken``. No value of the agent passes, the trace context
    included: ``build_gate`` turns the FastMCP telemetry off, so the link takes
    no trace context from the ``reststroke-answer`` call.

    When the tool answers, the outcome goes to reststroke. The result reaches
    the agent as the tool sent it, a tool error included (``_as_sent``). A
    forward that gives no result gives a fixed refusal, with no error text: it
    may carry the URL of the tool server. It reports no outcome, because the
    call may have run or not. The call is never forwarded again. The end of the
    ``time_limit`` of the tool server, a list before the call
    (``_list_before_call``) that fails, and a result that is not final, are
    such failures.
    """
    try:
        async with tool_client(server) as client:
            output_schema = await _list_before_call(client, content.tool)
            result = await client.call_tool_mcp(
                content.tool,
                content.arguments,
                meta={REQUESTER_KEY: requester, STABLE_ID_KEY: stable_id},
            )
    except Exception as error:  # noqa: BLE001
        _log_forward_failure(server.name, error, call_id, stable_id)
        raise _refuse(error=FORWARD_FAILED) from None
    await report_outcome(
        config,
        call_id,
        FAILED if result.is_error else SUCCEEDED,
        stable_id=stable_id,
    )
    return _as_sent(result, output_schema)


def _as_sent(result: CallToolResult, output_schema: dict | None) -> ToolResult:
    """Return the result of a tool as the proxy gives it at the arrival.

    This follows ``ProxyTool.run`` of FastMCP 4.2.11, so the two paths differ
    only by the wait for a person. Each content block, the structured content,
    the error flag and the ``_meta`` pass. The ``_meta`` goes through the
    filter of the proxy: it drops the keys of the link and the ``serverInfo`` of
    the tool server, and the gate then stamps its own. ``RawStructuredToolResult``
    takes the structured content when the result has the field and the value is
    not an object, or the tool has an output schema that is not an object
    (``output_schema``, from the list of the link). It is used only then,
    because ``ToolResult`` refuses a value that is not an object and
    ``RawStructuredToolResult`` puts a value under ``result`` toward an agent of
    2025-11-25, an object included.
    """
    meta = _forwardable_server_meta(result.meta) or None
    structured = result.structured_content
    if "structured_content" in result.model_fields_set and (
        not isinstance(structured, dict)
        or (output_schema is not None and not is_object_schema(output_schema))
    ):
        return RawStructuredToolResult(
            content=result.content,
            structured_content=structured,
            meta=meta,
            is_error=result.is_error,
        )
    return ToolResult(
        content=result.content,
        structured_content=structured,
        meta=meta,
        is_error=result.is_error,
    )


def host_check_options(config: GateConfig) -> dict[str, Any]:
    """Return the keyword arguments of FastMCP that check Host and Origin.

    The check is on whatever the bind address, because the FastMCP default is
    off. A value that the start passes wins over the environment variable
    ``FASTMCP_HTTP_HOST_ORIGIN_PROTECTION``, and the lists that it passes are
    not widened by ``FASTMCP_HTTP_ALLOWED_HOSTS`` or
    ``FASTMCP_HTTP_ALLOWED_ORIGINS``. The list of allowed origins is empty: an
    agent is not a browser and sends no Origin, and FastMCP lets a request with
    no Origin pass.
    """
    return {
        "host_origin_protection": True,
        "allowed_hosts": list(config.allowed_hosts),
        "allowed_origins": [],
    }


def build_gate(config: GateConfig) -> FastMCP:
    """Return the gate: one proxy with its middleware for each tool server.

    It turns the FastMCP telemetry off for the whole process: with it on, the
    link to a tool server carries the trace context of the agent in ``_meta``.
    """
    fastmcp.settings.telemetry_mode = "off"
    sign_in = config.sign_in
    gate = FastMCP(
        "reststroke-gate",
        version=version("django-reststroke"),
        auth=sign_in_provider(sign_in) if sign_in else None,
        dereference_schemas=False,
    )
    install_entrance(gate)
    gate.add_middleware(AnnouncementMiddleware())
    servers = {server.name: server for server in config.servers}
    for server in config.servers:
        proxy = create_proxy(
            tool_client(server),
            name=server.name,
            # A list error of the tool server raises, so the gate sends no
            # report and the tool server stays closed; the default turns
            # it into an empty list, which reststroke stores.
            provider_error_strategy="raise",
            # The agent gets each definition as the tool server serves it, the
            # one that reststroke stores. The default replaces a $ref by its
            # content and drops $defs, for the gate and for each proxy.
            dereference_schemas=False,
        )
        proxy.add_middleware(GateMiddleware(server, config, proxy))
        gate.mount(proxy, namespace=server.name)

    @gate.tool(
        name=ANSWER_TOOL,
        description=(
            "Ask if a person accepted a call that was pending. Pass the handle "
            "from the pending result. On yes, the call is sent to its tool once "
            "and this gives the tool result; on no, this gives the reason (empty "
            "when reststroke already recorded its forward); on pending, ask "
            "again later with the same handle. Send the agent key in the _meta "
            "key io.github.tryph0n.reststroke/agent_key of this call, as for a "
            "tool call: only the agent that sent the call may come back for it. "
            "A handle lives until the deadline of its call, given as deadline in "
            f"the pending result (ISO 8601, UTC); after it, this gives the error "
            f"{CALL_EXPIRED}. A restart of the gate keeps the handle. A handle "
            "works once: once reststroke has recorded the forward of the call, a "
            "come back gets no with an empty reason. This does not say that the "
            "call ran: the forward may have failed or been cancelled before the "
            "call reached its tool. Do not send the call again before a person "
            "has checked whether it ran. After a failure of reststroke, or when "
            "you cancel this call before that record, the handle stays: ask "
            "again with the same handle (after a failure, this gives pending "
            "again). If the call changed after a person accepted it, this gives "
            f"the error {CALL_CHANGED} and the call does not run."
        ),
    )
    async def reststroke_answer(handle: str, ctx: Context) -> ToolResult:
        person = None
        if sign_in:
            person = signed_in(sign_in)
            if person is None:
                raise _refuse(error=NO_ANSWER)
        agent_key = _agent_field(ctx.request_context.meta, "agent_key")
        opened = open_handle(config.handle_secret, handle)
        # The owner check comes before the deadline check, so a holder of the
        # handle of another agent learns nothing, not even that it is past. A
        # key that cannot be encoded is no key of reststroke: no hash is tried.
        if (
            opened is None
            or has_unstorable(agent_key)
            or not hmac.compare_digest(
                _owner(agent_key, person.user if person else None),
                opened.owner_digest,
            )
        ):
            raise _refuse(error=UNKNOWN_HANDLE)
        if is_past(opened.deadline):
            raise _refuse(error=CALL_EXPIRED)
        return await _come_back(handle, opened)

    def _still_pending(handle: str, opened: OpenedHandle) -> ToolError:
        """Return the pending result of an unchanged handle, or its expiry."""
        if is_past(opened.deadline):
            return _refuse(error=CALL_EXPIRED)
        return _pending(handle, opened.deadline)

    async def _come_back(handle: str, opened: OpenedHandle) -> ToolResult:
        answer = await ask_answer(config, opened.call_id)
        if answer.answer == "yes":
            return await _run_checked(handle, opened, answer.content)
        if answer.error or answer.answer == "pending":
            # A failure of reststroke leaves the call as it was: the handle
            # works again, and the agent asks again until the deadline.
            raise _still_pending(handle, opened)
        raise _refuse(reason=answer.reason)

    async def _run_checked(
        handle: str, opened: OpenedHandle, content: Content | None
    ) -> ToolResult:
        """Run an accepted call only if its content is what the handle covers."""
        digest = None
        if content is not None:
            # A number or a nesting that the digest refuses is no content.
            with contextlib.suppress(ValueError, RecursionError):
                digest = _content(content)
        if digest is None:
            # A reststroke that gives no content yet must not run a call.
            logger.warning(
                "the later answer of call %s has no usable content: code=bad_content",
                opened.call_id,
                extra=log_fields(
                    Event.CALL_CONTENT_UNUSABLE,
                    call_id=opened.call_id,
                    reason_code="bad_content",
                ),
            )
            raise _still_pending(handle, opened)
        if not hmac.compare_digest(digest, opened.content_digest):
            logger.warning(
                "call %s changed after the check, so the gate runs nothing: code=%s",
                opened.call_id,
                CALL_CHANGED,
                extra=log_fields(
                    Event.CALL_CONTENT_CHANGED,
                    call_id=opened.call_id,
                    reason_code=CALL_CHANGED,
                ),
            )
            raise _refuse(error=CALL_CHANGED)
        server = servers.get(content.server)
        if server is None:
            # The config of a restarted gate no longer names the tool server.
            logger.warning(
                "call %s names a tool server that the gate does not serve: "
                "code=unknown_server",
                opened.call_id,
                extra=log_fields(
                    Event.UNKNOWN_TOOL_SERVER,
                    call_id=opened.call_id,
                    reason_code="unknown_server",
                ),
            )
            raise _refuse(error=NO_ANSWER)
        # The deadline can pass while reststroke answers: a handle past its
        # deadline never leads to a forward.
        if is_past(opened.deadline):
            raise _refuse(error=CALL_EXPIRED)
        answer = await ask_forward(config, opened.call_id)
        if answer.error or answer.answer == "pending":
            # The forward route gives "yes" to one request only, so the call
            # reaches its tool at most once.
            raise _still_pending(handle, opened)
        if answer.answer == "yes":
            if not answer.requester or not answer.stable_id:
                raise _refuse(error=NO_ANSWER)
            _check_requester(
                opened.call_id,
                content.requester,
                answer.requester,
                stable_id=answer.stable_id,
            )
            return await _forward(
                config,
                server,
                opened.call_id,
                content,
                answer.requester,
                answer.stable_id,
            )
        raise _refuse(reason=answer.reason)

    return gate
