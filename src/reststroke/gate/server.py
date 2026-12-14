"""The MCP server of the gate: one proxy for each tool server.

The gate speaks MCP 2025-11-25 to each tool server, on both paths and for the
tool list, whatever the revision of the agent (``TOOL_SERVER_MODE``). It offers a tool
server no sampling, elicitation or roots: the proxy clients declare none, so a
tool server that asks gets an error and the agent never sees the request.

The session start announces only what the gate serves (``AnnouncementMiddleware``):
the capability ``tools``, with no sub-capability, and no extension. The gate
passes no log message of a tool server and sends it no ``logging/setLevel``.

The agent sees the tools as ``<server>_<tool>``. Each call carries its agent
fields in the ``_meta`` of ``tools/call``, under the keys ``META_PREFIX`` plus
the field name; the field ``agent_key`` is the key of the agent, which tells
reststroke which agent calls (#190). The gate asks reststroke for the answer.
On "yes" it asks reststroke to forward the call, and it sends the call to the
tool only on a "yes" to that request. That "yes" carries the requester that
reststroke recorded, and the gate gives it to the tool in the ``_meta`` key
``REQUESTER_KEY``. No other ``_meta`` value of the agent reaches the tool.
When the tool answers, the gate reports the outcome to
reststroke: "failed" for a tool error, else "succeeded" (#185). On "pending"
the agent gets a handle and the deadline of the call, and it comes back with
the tool ``reststroke-answer``, with its key in the same ``_meta`` key. The gate
gives the call only to the agent whose key sent it (#191). A handle lives until
that deadline (#186).

In sign-in mode (#374), the token of the request names the person: the arrival
gets ``requester`` from the claim ``requester_claim`` of the token and
``requester_proven: true``, whatever the ``_meta`` says, and a handle is bound
to the pair ``iss`` and ``sub`` of the token as well as to the key. A call or a
come back with no checked token is refused before any arrival and any handle.

On each ``tools/list``, the gate reports the tools that each tool server serves
to reststroke, which stores their definitions: a changed definition makes its
tool to review (#187). When reststroke does not store them, the list leaves the
tools of that server out, so an agent never sees a definition that reststroke
did not get. After a report that reststroke refuses (400, 413, 415 or 422), the gate
sends a notice, so that reststroke forgets the definitions of the tools of that
server (#291).

Each tool server is open or closed (#291). It is closed at start and while a
list and its report run, and it opens only when reststroke stores the report.
A call to a closed tool server first lists it; if it stays closed, the call is
refused with ``no_answer`` before its arrival. The FastMCP ``Client`` lists the
tools only after the result of a call, and the proxy of the gate lists a tool
server with no middleware, so without this a call by name could reach
reststroke with no stored report.
"""

import asyncio
import json
import logging
from collections.abc import Sequence
from importlib.metadata import version
from typing import Any

import fastmcp
from fastmcp import Context, FastMCP
from fastmcp.client import Client
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.exceptions import McpError, ToolError
from fastmcp.server import create_proxy
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.server.providers.proxy import ProxyClient
from fastmcp.tools.base import Tool, ToolResult
from mcp.types import (
    DiscoverResult,
    InitializeResult,
    ServerCapabilities,
    ToolsCapability,
)

from reststroke.gate.client import (
    FAILED,
    NO_ANSWER,
    SUCCEEDED,
    ToolsNotStored,
    ask_answer,
    ask_forward,
    report_outcome,
    report_refused,
    report_tools,
    send_call,
)
from reststroke.gate.config import GateConfig, ToolServer
from reststroke.gate.pending import (
    InUse,
    KeptCall,
    PendingStore,
    handle_expired,
    is_past,
)
from reststroke.gate.revisions import MODERN_REVISION
from reststroke.gate.sign_in import sign_in_provider, signed_in
from reststroke.utils.keys import key_hash

logger = logging.getLogger(__name__)

TOOL_SERVER_MODE = "legacy"  # FastMCP name of the handshake era: MCP 2025-11-25.

META_PREFIX = "io.github.tryph0n.reststroke/"

REQUESTER_KEY = META_PREFIX + "requester"

REQUIRED_FIELDS = ("agent_key", "requester", "session_reference", "origin_reference")
OPTIONAL_FIELDS = ("requester_message", "justification", "evidence")

PASSED_REQUESTS = frozenset(
    {"initialize", "server/discover", "ping", "tools/list", "tools/call"}
)
REQUEST_REFUSED_TEXT = "The gate does not pass this request."
METHOD_NOT_FOUND = -32601  # The JSON-RPC 2.0 error code.

ANSWER_TOOL = "reststroke-answer"
FORWARD_FAILED = "forward_failed"
# The deadline of the call has passed: the gate dropped its handle (#186).
CALL_EXPIRED = "call_expired"
UNKNOWN_HANDLE = "unknown_handle"
TOOL_ERROR_TEXT = "The tool returned an error."
PENDING_NEXT = (
    f"Call {ANSWER_TOOL} with this handle later, before the deadline, to learn "
    "if a person accepted the call."
)


def announced_capabilities() -> ServerCapabilities:
    """Return what the gate announces: the tool list and the calls, nothing else.

    No ``listChanged``: the gate opens a new session to a tool server for each
    request, so it never gets a change notice, and in 2026-07-28 it refuses
    ``subscriptions/listen``. No ``logging``: the gate passes no log message.
    """
    return ServerCapabilities(tools=ToolsCapability())


def tool_transport(server: ToolServer) -> StreamableHttpTransport:
    """Return the transport to a tool server; the only place that sends its key."""
    return StreamableHttpTransport(
        server.url, headers={"Authorization": f"Bearer {server.key}"}
    )


def _agent_field(meta: dict | None, field: str) -> str:
    """Return a required ``_meta`` field of the agent, or refuse as missing."""
    value = (meta or {}).get(META_PREFIX + field)
    if not isinstance(value, str) or not value:
        raise _refuse(error="missing_field", field=field)
    return value


def _refuse(**result: object) -> ToolError:
    return ToolError(json.dumps({"answer": "no", **result}))


def _pending(handle: str | None, kept: KeptCall) -> ToolError:
    """Return the pending result, or ``CALL_EXPIRED`` when no handle was kept."""
    if handle is None:
        return _refuse(error=CALL_EXPIRED)
    return ToolError(
        json.dumps(
            {
                "answer": "pending",
                "handle": handle,
                "deadline": kept.deadline.isoformat(),
                "next": PENDING_NEXT,
            }
        )
    )


def _log_forward_failure(server_name: str, error: Exception) -> None:
    logger.warning(
        "forward to tool server %s failed: %s", server_name, type(error).__name__
    )


class RequestListMiddleware(Middleware):
    """Refuse each request of the agent that is not in ``PASSED_REQUESTS``.

    The list is closed: a method that the gate does not name, such as a method
    of a later MCP version, is refused too. The notifications pass.
    """

    async def on_message(
        self,
        context: MiddlewareContext,
        call_next: CallNext,
    ) -> object:
        """Raise an MCP error for a request outside the list."""
        if context.type == "request" and context.method not in PASSED_REQUESTS:
            raise McpError(code=METHOD_NOT_FOUND, message=REQUEST_REFUSED_TEXT)
        return await call_next(context)


class AnnouncementMiddleware(Middleware):
    """Replace the capabilities that FastMCP announces at the session start.

    FastMCP announces the same features for any server: prompts, resources,
    logging, change notices and the MCP Apps extension. The gate refuses the
    requests that use them (``RequestListMiddleware``), so it announces none.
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
    """Ask reststroke before a call reaches the tool server ``server_name``.

    ``proxy`` is the proxy of that tool server, which runs this middleware.
    ``stored`` is true while the tool server is open: the last report of its
    tools is stored. One list and its report run at a time (``report_lock``).
    """

    def __init__(
        self, server_name: str, config: GateConfig, store: PendingStore, proxy: FastMCP
    ) -> None:
        self.server_name = server_name
        self.config = config
        self.store = store
        self.proxy = proxy
        self.stored = False
        self.report_lock = asyncio.Lock()

    async def on_list_tools(
        self,
        context: MiddlewareContext,
        call_next: CallNext,
    ) -> Sequence[Tool]:
        """Report the served tools to reststroke, then give them to the list (#187).

        The names have no namespace here: this middleware runs on the proxy of
        one tool server. When the report fails, this raises, and FastMCP leaves
        the tools of this server out of the list of the gate. After a refused
        report, it first sends the notice (#291). The tool server is closed
        from the start of the list and opens only when the report is stored,
        so any other end, a cancel included, leaves it closed.
        """
        async with self.report_lock:
            self.stored = False
            served = await call_next(context)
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
            if not answer.requester:
                raise _refuse(error=NO_ANSWER)
            meta.clear()
            meta[REQUESTER_KEY] = answer.requester
            try:
                result = await call_next(context)
            except Exception as error:  # noqa: BLE001
                _log_forward_failure(self.server_name, error)
                raise _refuse(error=FORWARD_FAILED) from None
            await report_outcome(
                self.config, call_id, FAILED if result.is_error else SUCCEEDED
            )
            return result
        if answer.answer == "pending":
            kept = KeptCall(
                self.server_name,
                context.message.name,
                arguments,
                call_id,
                answer.deadline,
                key_hash(str(body["agent_key"])),
                person.user if person else None,
            )
            raise _pending(self.store.keep(kept), kept)
        if answer.error:
            raise _refuse(error=NO_ANSWER)
        raise _refuse(reason=answer.reason)


async def _forward(
    config: GateConfig, server: ToolServer, kept: KeptCall, requester: str
) -> ToolResult:
    """Send a call to its tool server, with no ``_meta`` of the agent.

    The ``_meta`` is ``REQUESTER_KEY``, the requester that reststroke
    recorded, plus the keys that the link sets for itself, such as its own
    ``progressToken``. No value of the agent passes, the trace context
    included: ``build_gate`` turns the FastMCP telemetry off, so the link takes
    no trace context from the ``reststroke-answer`` call.

    When the tool answers, the outcome goes to reststroke. A tool error reaches
    the agent with the text of the tool. A forward that gives no result gives a
    fixed refusal, with no error text: it may carry the URL of the tool server.
    It reports no outcome, because the call may have run or not. The call is
    never forwarded again.
    """
    try:
        async with Client(tool_transport(server), mode=TOOL_SERVER_MODE) as client:
            result = await client.call_tool_mcp(
                kept.tool, kept.arguments, meta={REQUESTER_KEY: requester}
            )
    except Exception as error:  # noqa: BLE001
        _log_forward_failure(server.name, error)
        raise _refuse(error=FORWARD_FAILED) from None
    await report_outcome(config, kept.call, FAILED if result.is_error else SUCCEEDED)
    if result.is_error:
        text = "".join(block.text for block in result.content if hasattr(block, "text"))
        raise ToolError(text or TOOL_ERROR_TEXT)
    return ToolResult(
        content=result.content, structured_content=result.structured_content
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
    )
    gate.add_middleware(RequestListMiddleware())
    gate.add_middleware(AnnouncementMiddleware())
    store = PendingStore()
    servers = {server.name: server for server in config.servers}
    for server in config.servers:
        proxy = create_proxy(
            ProxyClient(
                tool_transport(server),
                forward_incoming_headers=False,
                mode=TOOL_SERVER_MODE,
                roots=None,
                sampling_handler=None,
                elicitation_handler=None,
                log_handler=None,
            ),
            name=server.name,
            # A list error of the tool server raises, so the gate sends no
            # report and the tool server stays closed (#291); the default turns
            # it into an empty list, which reststroke stores.
            provider_error_strategy="raise",
        )
        proxy.add_middleware(GateMiddleware(server.name, config, store, proxy))
        gate.mount(proxy, namespace=server.name)

    @gate.tool(
        name=ANSWER_TOOL,
        description=(
            "Ask if a person accepted a call that was pending. Pass the handle "
            "from the pending result. On yes, the call is sent to its tool once "
            "and this gives the tool result; on no, this gives the reason; on "
            "pending, ask again later with the same handle. Send the agent key in "
            "the _meta key io.github.tryph0n.reststroke/agent_key of this call, "
            "as for a tool call: only the agent that sent the call may come "
            "back for it. A handle lives until "
            "the deadline of its call, given as deadline in the pending result "
            f"(ISO 8601, UTC); after it, this gives the error {CALL_EXPIRED}. A "
            "handle works once and is lost when the gate restarts; but after a "
            "failure of reststroke, or when you cancel this call before the gate "
            "starts to send the call to its tool, it stays: ask again with the same "
            "handle (after a failure, this gives pending again)."
        ),
    )
    async def reststroke_answer(handle: str, ctx: Context) -> ToolResult:
        person = None
        if sign_in:
            person = signed_in(sign_in)
            if person is None:
                raise _refuse(error=NO_ANSWER)
        agent_key = _agent_field(ctx.request_context.meta, "agent_key")
        kept = store.take(handle, agent_key, person.user if person else None)
        if kept is None:
            expired = handle_expired(handle)
            raise _refuse(error=CALL_EXPIRED if expired else UNKNOWN_HANDLE)
        if isinstance(kept, InUse):
            raise _pending(handle, kept.kept)
        try:
            return await _come_back(handle, kept)
        finally:
            store.finish(handle)

    async def _come_back(handle: str, kept: KeptCall) -> ToolResult:
        try:
            answer = await ask_answer(config, kept.call)
            if answer.answer == "yes":
                # The deadline can pass while reststroke answers: a handle past
                # its deadline never leads to a forward.
                if is_past(kept.deadline):
                    raise _refuse(error=CALL_EXPIRED)
                answer = await ask_forward(config, kept.call)
        except asyncio.CancelledError:
            # The agent stopped waiting before the "yes" of the forward: the
            # call is as it was, so the handle stays. Past the deadline,
            # put_back keeps nothing. The cancel must still end the request.
            store.put_back(handle, kept)
            raise
        if answer.error or answer.answer == "pending":
            # A failure of reststroke leaves the call as it was: the handle
            # stays, and the agent asks again until the deadline. The forward
            # route gives "yes" to one request only, so the call reaches its
            # tool at most once.
            raise _pending(store.put_back(handle, kept), kept)
        if answer.answer == "yes":
            if not answer.requester:
                raise _refuse(error=NO_ANSWER)
            return await _forward(config, servers[kept.server], kept, answer.requester)
        raise _refuse(reason=answer.reason)

    return gate
