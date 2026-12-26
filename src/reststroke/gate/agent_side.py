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
from collections.abc import Awaitable, Callable, Iterator
from contextlib import AsyncExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx2
from fastmcp import Client
from fastmcp.client.client import CallToolResult
from fastmcp.client.transports import StreamableHttpTransport, infer_transport
from mcp.shared.exceptions import MCPError
from mcp.types import CONNECTION_CLOSED, Tool

from reststroke.gate.names import ANSWER_TOOL, META_PREFIX
from reststroke.utils.log_fields import Event, log_fields

logger = logging.getLogger(__name__)

POLL_INTERVAL_MAX = 60.0
WAIT_LIMIT_MAX = 86400.0

# The statuses that say to ask again later, of a proxy or of a gate that gets no
# answer from reststroke. RFC 9110, section 15.6.4: the condition of a 503 "will
# likely be alleviated after some delay". A 502 or a 504 comes from a proxy whose
# server is away (sections 15.6.3 and 15.6.5).
_AWAY_STATUSES = (
    httpx2.codes.BAD_GATEWAY,
    httpx2.codes.SERVICE_UNAVAILABLE,
    httpx2.codes.GATEWAY_TIMEOUT,
)

# The HTTP statuses that the current request got, or None outside a request. The
# MCP client sends each POST in the context of its caller, so two requests on one
# connection never read the statuses of each other.
_statuses: ContextVar[list[int] | None] = ContextVar("_statuses", default=None)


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
    """
    if isinstance(error, MCPError):
        return error.code in (CONNECTION_CLOSED, httpx2.codes.REQUEST_TIMEOUT)
    return isinstance(error, httpx2.TransportError) or (
        isinstance(error, RuntimeError)
        and str(error).startswith("Client failed to connect")
    )


async def _note_status(response: httpx2.Response) -> None:
    """Note the status of a POST for the request that sent it.

    A tool list does not count. The MCP client asks for one after the answer of
    a tool, to check that answer: its 503 does not say that the tool got no
    answer, and a new come back would then get no with an empty reason.
    """
    statuses, request = _statuses.get(), response.request
    if statuses is None or request.method != "POST":
        return
    if b'"method":"tools/list"' not in await request.aread():
        statuses.append(response.status_code)


@contextmanager
def _telling_away() -> Iterator[None]:
    """Raise ``GateAway`` for an ``MCPError`` whose last status is 502, 503 or 504."""
    statuses: list[int] = []
    token = _statuses.set(statuses)
    try:
        yield
    except MCPError as error:
        if statuses and statuses[-1] in _AWAY_STATUSES:
            raise GateAway(error.code, error.message, error.data) from error
        raise
    finally:
        _statuses.reset(token)


def _noting(transport: Any) -> Any:
    """Return a copy of ``transport`` that notes the status of each POST.

    Several connections can share the transport of the caller, so it stays as it
    is. The copy keeps its auth object, its headers and its HTTP client: the one
    of its own factory, else the one that FastMCP makes, with its ``verify`` and
    no limit on the wait for an answer. Only the Streamable HTTP transport gives
    a status; another one is returned as it is.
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
        return client

    noting = copy.copy(transport)
    noting.httpx_client_factory = factory
    return noting


class GateConnection:
    """A FastMCP client on one transport, opened when a request needs it.

    A client stays broken once its connection is lost, even when the gate is up
    again. The request that finds the connection lost drops the client and
    raises the error; the next request opens a new client on the same
    transport, so the auth object of the run, and its tokens, stay.

    Over HTTP, an opening or a tool call that gets 502, 503 or 504 raises
    ``GateAway``. The transport itself is never changed: several connections can
    share it.
    """

    def __init__(self, transport: Any) -> None:
        self._transport = transport
        self._stack: AsyncExitStack | None = None
        self._client: Client | None = None

    async def _run(self, action: Callable[[Client], Awaitable[Any]]) -> Any:
        try:
            if self._client is None:
                stack = AsyncExitStack()
                client = Client(_noting(self._transport))
                with _telling_away():
                    self._client = await stack.enter_async_context(client)
                self._stack = stack
            with _telling_away():
                return await action(self._client)
        except Exception as error:
            if is_lost(error):
                await self.close()
            raise

    async def list_tools(self) -> list[Tool]:
        """Return the tools of the gate."""
        return await self._run(lambda client: client.list_tools())

    async def call_tool(self, name: str, arguments: dict, meta: dict) -> CallToolResult:
        """Call a tool and return its result, also when the tool gives an error."""
        return await self._run(
            lambda client: client.call_tool(
                name, arguments, meta=meta, raise_on_error=False
            )
        )

    async def close(self) -> None:
        """Close the client; its exit error, if any, comes from a broken link."""
        stack, self._stack, self._client = self._stack, None, None
        if stack is not None:
            try:
                await stack.aclose()
            except Exception as error:
                logger.debug(
                    "The closed connection raised on its exit",
                    exc_info=True,
                    extra=log_fields(
                        Event.CONNECTION_CLOSE_FAILED, error_type=type(error).__name__
                    ),
                )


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


def _text_of(result: CallToolResult) -> str:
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


def pending_body(result: CallToolResult) -> dict | None:
    """Return the body of a result that says a person has not decided yet.

    A result that is not an error gives None, and so does an error whose text
    is not a pending body (see ``pending_text_body``).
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

    Returns:
        The final answer, or an answer in error whose text is the JSON text
        ``{"answer": "pending", "stopped": "deadline" | "wait_limit", "handle":
        ...}``.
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
            return GateAnswer(_text_of(result), result.is_error, waited=True)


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
    new call.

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
