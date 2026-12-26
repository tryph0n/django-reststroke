"""The agent side of the gate: send a call, wait for a person, get the answer.

Nothing here imports Django, LangGraph, LangChain or the gate server: a program
that drives its own model, with any framework, calls ``send_call`` and gets the
final answer as a ``GateAnswer``. The module needs the extra ``gate`` (FastMCP
and httpx2). Its logger, ``reststroke.gate.agent_side``, runs in the agent
program, not in the gate.
"""

import asyncio
import copy
import json
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

import httpx2
from fastmcp import Client
from fastmcp.client.client import CallToolResult as FastMCPCallToolResult
from fastmcp.client.transports import StreamableHttpTransport, infer_transport
from fastmcp.client.transports.base import TransportOptions
from mcp import ClientSession
from mcp.shared.exceptions import MCPError
from mcp.types import CONNECTION_CLOSED, CallToolResult, Tool

from reststroke.gate.names import ANSWER_TOOL, META_PREFIX
from reststroke.utils.log_fields import Event, log_fields

logger = logging.getLogger(__name__)

POLL_INTERVAL_MAX = 60.0
WAIT_LIMIT_MAX = 86400.0

# The seconds that a POST waits for a byte of its answer, when its client gives no
# limit. It is the default of the MCP SDK for the stream of a response
# (``MCP_DEFAULT_SSE_READ_TIMEOUT``). The gate sends a ping each 15 seconds while a
# tool runs, so a silence of this length means that the gate is gone.
SILENCE_LIMIT = 300.0

# The answer of a wait that cannot say whether the call ran. A model reads a "no"
# with an empty reason as a refusal, so the wait never gives it (a call that the
# gate already let through gets it from reststroke).
_MAY_HAVE_RUN = json.dumps(
    {
        "answer": "no",
        "error": "may_have_run",
        "next": (
            "This is not a refusal. The call may have run. Do not send it again "
            "before a person has checked in the tool whether it ran."
        ),
    }
)

# The statuses that say to ask again later, of a proxy or of a gate that gets no
# answer from reststroke. RFC 9110, section 15.6.4: the condition of a 503 "will
# likely be alleviated after some delay". A 502 or a 504 comes from a proxy whose
# server is away (sections 15.6.3 and 15.6.5).
_AWAY_STATUSES = (
    httpx2.codes.BAD_GATEWAY,
    httpx2.codes.SERVICE_UNAVAILABLE,
    httpx2.codes.GATEWAY_TIMEOUT,
)

# The messages whose status counts: an opening, a tool list and a tool call.
_NOTED_METHODS = (
    b'"method":"initialize"',
    b'"method":"tools/list"',
    b'"method":"tools/call"',
)


@dataclass
class _Seen:
    """What the current request saw of the gate.

    Attributes:
        statuses: The HTTP statuses of its noted POSTs.
        silence: ``during`` when the gate went silent in the body of its answer
            to a tool call, ``before`` when it went silent earlier, else None.
    """

    statuses: list[int] = field(default_factory=list)
    silence: Literal["before", "during"] | None = None


# What the current request saw, or None outside a request. The MCP client sends
# each POST in the context of its caller, so two requests on one connection never
# read what the other saw.
_seen: ContextVar[_Seen | None] = ContextVar("_seen", default=None)


class _WentSilent(MCPError):
    """The gate took the call, then sent nothing for ``SILENCE_LIMIT`` seconds.

    It is a lost connection (``CONNECTION_CLOSED``), but the call may have run,
    so a wait does not ask again on it.
    """


class GateAway(MCPError):
    """The gate, or a proxy in front of it, answered 502, 503 or 504.

    It is the ``MCPError`` of the MCP client, with its code and its message,
    which are the same for each HTTP status. A wait asks again on it; the first
    send of a call raises it.
    """


def is_lost(error: BaseException) -> bool:
    """Tell a lost connection from a refusal of the gate.

    A refusal is an ``MCPError`` with the code ``INTERNAL_ERROR``, also when it
    is a ``GateAway``: the gate or a proxy answered, and the connection stays
    usable. A lost connection is an ``MCPError`` ``CONNECTION_CLOSED``, an
    ``MCPError`` with the HTTP code 408 (FastMCP turns a connect timeout into
    it), a transport error, or the ``RuntimeError`` of a new connection that
    failed to open.

    A refusal is not proof that the call did not run: after a first send, a 502
    or a 504 of a proxy (``GateAway``) can come when the gate already took the
    call, so a program must not send it again before a person has checked.
    """
    if isinstance(error, MCPError):
        return error.code in (CONNECTION_CLOSED, httpx2.codes.REQUEST_TIMEOUT)
    return isinstance(error, httpx2.TransportError) or (
        isinstance(error, RuntimeError)
        and str(error).startswith("Client failed to connect")
    )


async def _is_noted(request: httpx2.Request) -> bool:
    """Tell if ``request`` is the POST of an opening, a tool list or a tool call.

    No other message counts. A tool list counts because the helper asks for it
    only before a call, and never to check a result (``_KeptResultSession``), so
    a status that comes after a result cannot hide it. A message written in
    another form is not noted, so the error of the MCP client is raised as it is.
    """
    if request.method != "POST":
        return False
    body = await request.aread()
    return any(method in body for method in _NOTED_METHODS)


async def _note_status(response: httpx2.Response) -> None:
    """Note the status of a noted POST."""
    seen = _seen.get()
    if seen is not None and await _is_noted(response.request):
        seen.statuses.append(response.status_code)


class _EndsOnSilence(httpx2.AsyncByteStream):
    """The body of an answer, that ends when the gate sends nothing for too long."""

    def __init__(
        self,
        stream: httpx2.AsyncByteStream,
        seen: _Seen,
        silence: Literal["before", "during"],
    ) -> None:
        self._stream = stream
        self._seen = seen
        self._silence = silence

    async def __aiter__(self) -> AsyncIterator[bytes]:
        try:
            async for chunk in self._stream:
                yield chunk
        except httpx2.ReadTimeout:
            self._seen.silence = self._silence

    async def aclose(self) -> None:
        await self._stream.aclose()


def _limited(client: httpx2.AsyncClient) -> None:
    """Make ``client`` stop its POSTs that wait for a gate that says nothing.

    A POST with no limit on the wait for a byte gets ``SILENCE_LIMIT``; a limit
    that the caller set stays. The MCP client closes its whole session on a read
    timeout, and a silent request would take the others with it. So a timeout
    before the answer becomes a 504, and one in the body of the answer ends the
    body; the request alone fails, and ``_telling_away`` tells why.
    """
    send = client.send

    async def send_limited(request: httpx2.Request, **options: Any) -> httpx2.Response:
        if request.method != "POST":
            return await send(request, **options)
        timeout = request.extensions.get("timeout", {})
        if timeout.get("read") is None:
            request.extensions["timeout"] = {**timeout, "read": SILENCE_LIMIT}
        seen = _seen.get()
        noted = seen is not None and await _is_noted(request)
        try:
            response = await send(request, **options)
        except httpx2.ReadTimeout:
            if noted:
                seen.silence = "before"
                seen.statuses.append(httpx2.codes.GATEWAY_TIMEOUT)
            return httpx2.Response(httpx2.codes.GATEWAY_TIMEOUT, request=request)
        if noted and isinstance(response.stream, httpx2.AsyncByteStream):
            # An opening or a tool list comes before the call: the gate has not
            # taken the call yet.
            taken = b'"method":"tools/call"' in await request.aread()
            response.stream = _EndsOnSilence(
                response.stream, seen, "during" if taken else "before"
            )
        return response

    client.send = send_limited


@contextmanager
def _telling_away() -> Iterator[None]:
    """Tell why an ``MCPError`` came, from what the request saw of the gate.

    A silence raises a lost connection, ``_WentSilent`` when the call was taken.
    Else a last status of 502, 503 or 504 raises ``GateAway``.
    """
    seen = _Seen()
    token = _seen.set(seen)
    try:
        yield
    except MCPError as error:
        if seen.silence == "during":
            raise _WentSilent(
                CONNECTION_CLOSED, "The gate went silent after it took the call"
            ) from error
        if seen.silence == "before":
            raise MCPError(
                CONNECTION_CLOSED, "The gate went silent before it answered"
            ) from error
        if seen.statuses and seen.statuses[-1] in _AWAY_STATUSES:
            raise GateAway(error.code, error.message, error.data) from error
        raise
    finally:
        _seen.reset(token)


def _noting(transport: Any) -> Any:
    """Return a copy of ``transport`` that notes the status of each POST.

    Several connections can share the transport of the caller, so it stays as it
    is. The copy keeps its auth object, its headers and its HTTP client: the one
    of its own factory, else the one that FastMCP makes, with its ``verify`` and
    a limit on the silence of the gate (see ``_limited``). Only the Streamable
    HTTP transport gives a status; another one is returned as it is.
    """
    transport = infer_transport(transport)
    if not isinstance(transport, StreamableHttpTransport):
        return transport
    given_factory, verify = transport.httpx_client_factory, transport.verify

    def factory(**options: Any) -> httpx2.AsyncClient:
        if given_factory is not None:
            client = given_factory(**options)
        else:
            options.setdefault("timeout", httpx2.Timeout(30.0, read=None))
            if verify is not None:
                options["verify"] = verify
            client = httpx2.AsyncClient(**options)
        client.event_hooks.setdefault("response", []).append(_note_status)
        _limited(client)
        return client

    noting = copy.copy(transport)
    noting.httpx_client_factory = factory
    return noting


class _KeptResultSession(ClientSession):
    """A session that keeps the result of a tool, whatever its output schema says.

    ``ClientSession.call_tool()`` checks a good result against the output schema
    of the tool, and lists the tools first when it has none. MCP asks a client to
    validate structured results (Output Schema, "Clients SHOULD validate
    structured results against this schema"), but the tool already ran: the check
    can only lose the result, with an error that the program reads as a failed
    call. The gate keeps a result of its tool server for the same reason
    (ADR-004). FastMCP does the same in its proxy.
    """

    async def validate_tool_result(self, name: str, result: CallToolResult) -> None:
        return None


class _Link:
    """One client that several requests share, with a task that holds it open.

    The task opens the client and closes it, so a request that ends, fails or is
    cancelled cuts no other request. The last request to leave closes a client
    that is lost, or that nobody waits for any more while it opens.

    The client lists the tools once, before its first call of a tool of the
    program (a list that the program asked for counts). A client that speaks
    2026-07-28 needs the list to send an argument marked ``x-mcp-header``. A
    come back needs none: it has no marked argument.

    Attributes:
        over: The link takes no new request: its client is lost, closed or
            failed to open.
        task: The task that holds the client. It ends once the client is closed.
    """

    def __init__(self, transport: Any) -> None:
        self.over = False
        self._client = Client(_noting(transport))
        # FastMCP has no public setting for the session class of a client; its
        # own proxy sets this attribute the same way.
        self._client._transport_options = TransportOptions(
            session_class=_KeptResultSession
        )
        self._listed = False
        self._ready = asyncio.Event()
        self._failure: Exception | None = None
        self._requests = 0
        self.task = asyncio.create_task(self._hold())
        self.task.add_done_callback(lambda _: self._end())

    async def run(self, action: Callable[[Client], Awaitable[Any]]) -> Any:
        """Run ``action`` with the client, once it is open."""
        self._requests += 1
        try:
            await self._ready.wait()
            if self._failure is not None:
                raise self._failure
            with _telling_away():
                return await action(self._client)
        except Exception as error:
            self.over = self.over or is_lost(error)
            raise
        finally:
            self._requests -= 1
            if not self._requests and (self.over or not self._ready.is_set()):
                self.stop()

    async def list_tools(self) -> list[Tool]:
        """List the tools of the gate."""

        async def action(client: Client) -> list[Tool]:
            tools = await client.list_tools()
            self._listed = True
            return tools

        return await self.run(action)

    async def call_tool(self, name: str, arguments: dict, meta: dict) -> CallToolResult:
        """Call a tool, after the list of the tools unless it is a come back."""

        async def action(client: Client) -> CallToolResult:
            if name != ANSWER_TOOL and not self._listed:
                await client.list_tools()
                self._listed = True
            return await client.call_tool_mcp(name, arguments, meta=meta)

        return await self.run(action)

    def stop(self) -> None:
        """Start to close the client; ``task`` ends when it is closed."""
        self._end()
        # A second cancel would cut the exit of the client.
        if not self.task.cancelling():
            self.task.cancel()

    def _end(self, failure: Exception | None = None) -> None:
        """Take no new request, and raise an error in those that wait to start.

        The first failure counts; with none, the error is a lost connection.
        """
        self.over = True
        if self._failure is None:
            self._failure = failure or MCPError(CONNECTION_CLOSED, "Connection closed")
        self._ready.set()

    async def _hold(self) -> None:
        try:
            with _telling_away():
                async with self._client:
                    self._ready.set()
                    await asyncio.Event().wait()
        except Exception as error:
            if not self._ready.is_set():
                self._end(error)
                return
            logger.debug(
                "The closed connection raised on its exit",
                exc_info=True,
                extra=log_fields(
                    Event.CONNECTION_CLOSE_FAILED, error_type=type(error).__name__
                ),
            )


class GateConnection:
    """A FastMCP client on one transport, opened when a request needs it.

    Requests that run at the same time share one client. A client stays broken
    once its connection is lost, even when the gate is up again. A request that
    finds it lost raises the error, and the next request opens a new client on
    the same transport, so the auth object of the run, and its tokens, stay. The
    requests that still run on the lost client end on it, then it is closed.

    Over HTTP, an opening or a tool call that gets 502, 503 or 504 raises
    ``GateAway``. The transport itself is never changed: several connections can
    share it. Use a connection in one event loop, or close it before another loop
    uses it.
    """

    def __init__(self, transport: Any) -> None:
        self._transport = transport
        self._link: _Link | None = None
        self._links: set[_Link] = set()

    def _open_link(self) -> _Link:
        link = self._link
        if link is None or link.over:
            # With no await here, requests that start together find this link.
            link = self._link = _Link(self._transport)
            self._links.add(link)
            link.task.add_done_callback(lambda _: self._links.discard(link))
        return link

    async def list_tools(self) -> list[Tool]:
        """Return the tools of the gate."""
        return await self._open_link().list_tools()

    async def call_tool(self, name: str, arguments: dict, meta: dict) -> CallToolResult:
        """Call a tool and return its result, also when the tool gives an error.

        The result is the MCP result as the gate sent it, and it is not checked
        against the output schema of the tool: the tool already ran, so a check
        can only lose its result. It has no ``data``; read ``content`` and
        ``structured_content``.
        """
        return await self._open_link().call_tool(name, arguments, meta)

    async def close(self) -> None:
        """Close each client that is open or that opens.

        A request that runs meanwhile finds its connection lost. A request after
        the close opens a new client, also the next come back of a wait: end the
        waits first, or close again after them.
        """
        links = list(self._links)
        for link in links:
            link.stop()
        if links:
            await asyncio.wait([link.task for link in links])


@dataclass(frozen=True)
class GateAnswer:
    """The final answer of a call, as the gate gave it.

    Attributes:
        text: The text of the answer: the result of the tool, or the JSON object
            of a refusal or of a wait that ended with no decision.
        is_error: The gate marked the answer as an error: a refusal, a wait
            with no decision, or a tool that failed after the gate let the call
            pass.
        waited: The call waited for a person before this answer.
    """

    text: str
    is_error: bool
    waited: bool = False


type AnyCallToolResult = CallToolResult | FastMCPCallToolResult


def _text_of(result: AnyCallToolResult) -> str:
    return "".join(block.text for block in result.content if hasattr(block, "text"))


def _bounded(name: str, value: float, high: float) -> float:
    """Return ``value`` if it is above 0 and at most ``high``, else raise."""
    if not 0 < value <= high:
        raise ValueError(f"{name} must be above 0 and at most {high:g}: {value}")
    return value


def poll_interval_value(text: str | float) -> float:
    """Return a poll interval in seconds, above 0 and at most 60."""
    return _bounded("poll_interval", float(text), POLL_INTERVAL_MAX)


def wait_limit_value(text: str | float) -> float:
    """Return a wait limit in seconds, above 0 and at most one day."""
    return _bounded("wait_limit", float(text), WAIT_LIMIT_MAX)


def pending_text_body(text: str) -> dict | None:
    """Return the body of an error text that says a person has not decided yet.

    Pass only the text of a tool error: a text alone does not tell whether it
    comes from an error, and ``pending_body`` checks that first. A text of
    another kind gives None: a text that is not JSON (the error text of a
    tool), JSON that is not an object, or an object whose ``answer`` is not
    ``pending``.
    """
    try:
        body = json.loads(text)
    except ValueError:
        return None
    if isinstance(body, dict) and body.get("answer") == "pending":
        return body
    return None


def pending_body(result: AnyCallToolResult) -> dict | None:
    """Return the body of a result that says a person has not decided yet.

    It takes the MCP result of ``GateConnection.call_tool()`` and the result of
    ``fastmcp.Client.call_tool()``. A result that is not an error gives None, and
    so does an error whose text is not a pending body (see
    ``pending_text_body``).
    """
    return pending_text_body(_text_of(result)) if result.is_error else None


def _seconds_to(deadline: object) -> float | None:
    """Return the seconds until the ISO date ``deadline``, or None if unreadable."""
    try:
        moment = datetime.fromisoformat(str(deadline))
    except ValueError:
        return None
    if moment.tzinfo is None:
        return None
    return (moment - datetime.now(UTC)).total_seconds()


def _is_empty_no(result: AnyCallToolResult) -> bool:
    """Tell a "no" with an empty reason: the call was let through, then lost."""
    try:
        body = json.loads(_text_of(result))
    except ValueError:
        return False
    return (
        result.is_error
        and isinstance(body, dict)
        and body.get("answer") == "no"
        and body.get("reason") == ""
    )


def _stopped(reason: str, handle: str) -> str:
    return json.dumps({"answer": "pending", "stopped": reason, "handle": handle})


async def wait_for_decision(
    connection: GateConnection,
    pending: dict,
    *,
    agent_key: str,
    poll_interval: float,
    wait_limit: float,
) -> GateAnswer:
    """Come back to a call that waits for a person, with no model turn.

    The program asks with the handle each ``poll_interval`` seconds, until the
    answer is final, the deadline of the handle passes, or ``wait_limit``
    seconds pass. It also asks again when the connection is lost, on a new one,
    and when the gate or a proxy answers 502, 503 or 504. Any other error ends
    the wait. The handle names the call, so asking again never runs it twice.

    A gate that says nothing for ``SILENCE_LIMIT`` seconds does not hold the
    wait. When it sent nothing before its answer started, the wait asks again.
    When it went silent after it took the call, the call may have run, and the
    wait gives the ``may_have_run`` tool error. It gives that error too for the
    "no" with an empty reason of a call that the gate already let through,
    because a model reads that "no" as a refusal.

    Returns:
        The final answer, or an answer in error whose text is the JSON text
        ``{"answer": "pending", "stopped": "deadline" | "wait_limit", "handle":
        ...}`` or the ``may_have_run`` error.
    """
    handle = pending.get("handle", "")
    remaining = _seconds_to(pending.get("deadline"))
    reason = "wait_limit"
    if remaining is not None and remaining < wait_limit:
        wait_limit, reason = remaining, "deadline"
    end = time.monotonic() + wait_limit
    while True:
        await asyncio.sleep(max(0.0, min(poll_interval, end - time.monotonic())))
        if time.monotonic() >= end:
            return GateAnswer(_stopped(reason, handle), is_error=True, waited=True)
        try:
            result = await connection.call_tool(
                ANSWER_TOOL,
                {"handle": handle},
                {META_PREFIX + "agent_key": agent_key},
            )
        except _WentSilent:
            if time.monotonic() >= end:
                return GateAnswer(_stopped(reason, handle), is_error=True, waited=True)
            return GateAnswer(_MAY_HAVE_RUN, is_error=True, waited=True)
        except Exception as error:
            if not (isinstance(error, GateAway) or is_lost(error)):
                raise
            logger.info(
                "The gate does not answer: asking again with the same handle",
                extra=log_fields(
                    Event.GATE_NOT_ANSWERING, error_type=type(error).__name__
                ),
            )
            continue
        if pending_body(result) is None:
            text = _MAY_HAVE_RUN if _is_empty_no(result) else _text_of(result)
            return GateAnswer(text, result.is_error, waited=True)


async def send_call(
    connection: GateConnection,
    tool: str,
    arguments: dict,
    *,
    agent_key: str,
    requester: str,
    session_reference: str,
    origin_reference: str,
    requester_message: str = "",
    justification: str = "",
    evidence: str = "",
    poll_interval: float = 2.0,
    wait_limit: float = 600.0,
) -> GateAnswer:
    """Send one call to the gate and return its final answer.

    ``GateAnswer.is_error`` tells a result from a refusal or a tool error.

    The gate reads the fields below only from ``_meta``, so they are not
    arguments of the tool. A call that waits for a person is asked again with
    its handle by ``wait_for_decision``, with no model turn.

    The call itself is sent once. An error of this send is raised, whatever the
    HTTP status: the gate may have got the call, and a second send would be a
    new call. A gate that says nothing for ``SILENCE_LIMIT`` seconds ends the
    send with a lost connection (``is_lost`` is true).

    Args:
        connection: The connection to the gate.
        tool: The name of the tool.
        arguments: The arguments of the tool.
        agent_key: The key of the agent.
        requester: The person for whom the agent acts.
        session_reference: One value for the whole run.
        origin_reference: One value for each call.
        requester_message: The message of the person who started the run, as the
            program got it; never text that the model or a tool wrote. Left out
            when empty.
        justification: Why the agent calls the tool; left out when empty.
        evidence: The text that told it to; left out when empty.
        poll_interval: Seconds between two come-backs, see ``poll_interval_value``.
        wait_limit: The most seconds to wait, see ``wait_limit_value``.
    """
    fields = {
        "agent_key": agent_key,
        "requester": requester,
        "session_reference": session_reference,
        "origin_reference": origin_reference,
    }
    if requester_message:
        fields["requester_message"] = requester_message
    if justification:
        fields["justification"] = justification
    if evidence:
        fields["evidence"] = evidence
    result = await connection.call_tool(
        tool, arguments, {META_PREFIX + name: value for name, value in fields.items()}
    )
    if pending := pending_body(result):
        return await wait_for_decision(
            connection,
            pending,
            agent_key=agent_key,
            poll_interval=poll_interval,
            wait_limit=wait_limit,
        )
    return GateAnswer(_text_of(result), result.is_error)
