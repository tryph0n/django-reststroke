import asyncio
import json
import logging
import ssl
import subprocess
import sys
import threading
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx2
import pytest
from fastmcp import FastMCP
from fastmcp.client.transports import StreamableHttpTransport
from gate_helpers import PENDING
from gate_servers import StubReststroke, worker_port
from mcp.shared.exceptions import MCPError
from mcp.types import CONNECTION_CLOSED, INTERNAL_ERROR
from polling import wait_until, wait_until_async
from waiting_gate import waiting_gate

from reststroke.gate.agent_side import (
    POLL_INTERVAL_MAX,
    WAIT_LIMIT_MAX,
    GateConnection,
    is_lost,
    pending_body,
    poll_interval_value,
    send_call,
    wait_for_decision,
    wait_limit_value,
)
from reststroke.gate.names import ANSWER_TOOL
from reststroke.gate.revisions import SESSION_REVISION

TOOL = "docs_search"
DECLINED = {"call": "42", "answer": "no", "reason": "declined"}
LOST = "The gate does not answer: asking again with the same handle"
SENDING = {
    "agent_key": "key",
    "requester": "requester",
    "session_reference": "session",
    "origin_reference": "origin",
}
# What a gate that works answers to the MCP client around the calls.
WORKING = {
    "server/discover": 404,
    "initialize": {
        "protocolVersion": SESSION_REVISION,
        "capabilities": {"tools": {}},
        "serverInfo": {"name": "gate", "version": "1"},
    },
    "notifications/initialized": 202,
    "tools/list": {"tools": []},
}


class FakeConnection:
    """A ``GateConnection`` that gives one scripted outcome to each request."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.requests = []

    async def call_tool(self, name: str, arguments: dict, meta: dict):
        self.requests.append(name)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def said(body, *, is_error=True):
    """Return the result of a tool, as MCP sends it, with ``body`` as its text."""
    text = {"type": "text", "text": json.dumps(body)}
    return {"content": [text], "isError": is_error}


class HttpGate:
    """A gate over HTTP with no server, for the real MCP client.

    ``outcomes`` maps the name of a tool, or an MCP method, to what its next
    requests get, in order: an HTTP status, an exception (the connection is
    cut), an MCP result, or an async function that takes the arguments of the
    call and returns one of these. A request with no outcome left gets the one of
    ``WORKING``. ``requests`` holds the name of each request, and ``clients``
    each HTTP client that ``transport`` opened.
    """

    def __init__(self, outcomes):
        self.outcomes = {name: list(values) for name, values in outcomes.items()}
        self.requests = []
        self.clients = []
        self.transport = StreamableHttpTransport(
            "http://gate.example/mcp", auth="key", httpx_client_factory=self._open
        )

    def _open(self, **options):
        mock = httpx2.MockTransport(self._answer)
        self.clients.append(httpx2.AsyncClient(transport=mock, **options))
        return self.clients[-1]

    async def _answer(self, request):
        if request.method != "POST":
            return httpx2.Response(405)
        message = json.loads(request.content)
        name, params = message["method"], message.get("params", {})
        if name == "tools/call":
            name = params["name"]
        self.requests.append(name)
        left = self.outcomes.get(name)
        outcome = left.pop(0) if left else WORKING[name]
        if callable(outcome):
            outcome = await outcome(params["arguments"])
        if isinstance(outcome, Exception):
            raise outcome
        if isinstance(outcome, int):
            return httpx2.Response(outcome, json={"error": "no_answer"})
        body = {"jsonrpc": "2.0", "id": message["id"], "result": outcome}
        return httpx2.Response(200, json=body)

    def calls(self):
        """Return the names of the tools that were called, in order."""
        return [name for name in self.requests if name in (TOOL, ANSWER_TOOL)]


def run_on(transport, action):
    """Run ``action`` with a connection on ``transport``, then close it.

    A run that hangs fails after 15 seconds.
    """

    async def run():
        connection = GateConnection(transport)
        try:
            async with asyncio.timeout(15):
                return await action(connection)
        finally:
            await connection.close()

    return asyncio.run(run())


def send_on(transport, **options):
    """Send one call on ``transport`` and return its final answer."""
    options = {"poll_interval": 0.01, "wait_limit": 10, **options}
    return run_on(
        transport,
        lambda connection: send_call(connection, TOOL, {}, **SENDING, **options),
    )


def answer(body, *, is_error=True):
    text = SimpleNamespace(text=json.dumps(body))
    return SimpleNamespace(is_error=is_error, content=[text])


@pytest.fixture
def waiting(tmp_path):
    with waiting_gate(tmp_path) as gate:
        yield gate


@pytest.fixture
def log(caplog):
    with caplog.at_level(logging.INFO, logger="reststroke.gate.agent_side"):
        yield caplog


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        pytest.param(answer(PENDING, is_error=False), None, id="not-an-error"),
        pytest.param(
            SimpleNamespace(is_error=True, content=[SimpleNamespace(text="boom")]),
            None,
            id="error-text-not-json",
        ),
        pytest.param(answer(["pending"]), None, id="json-not-an-object"),
        pytest.param(answer(DECLINED), None, id="another-answer"),
        pytest.param(answer(PENDING), PENDING, id="pending"),
    ],
)
def test_only_an_error_that_says_pending_gives_a_pending_body(result, expected):
    assert pending_body(result) == expected


def gets(stub):
    return [r for r in stub.requests if r["method"] == "GET"]


def posts(stub):
    return [
        r
        for r in stub.requests
        if (r["method"], r["path"]) == ("POST", "/reststroke/calls/")
    ]


async def send_through(url, **options):
    connection = GateConnection(StreamableHttpTransport(url, auth="key"))
    try:
        return await send_call(
            connection, TOOL, {"query": "leave"}, **SENDING, **options
        )
    finally:
        await connection.close()


def test_the_agent_side_loads_no_agent_framework_and_no_gate_server():
    code = (
        "import sys\n"
        "from reststroke.gate.agent_side import GateConnection, send_call\n"
        "print([m for m in sys.modules if m.startswith(('langgraph', 'langchain',"
        " 'reststroke.gate.server'))])\n"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True
    )

    assert result.stdout.strip() == "[]"


def test_a_wait_past_the_wait_limit_ends_with_a_result_that_says_so(waiting):
    stub, start_gate = waiting

    with start_gate() as url:
        final = asyncio.run(send_through(url, poll_interval=0.1, wait_limit=0.8))

    body = json.loads(final.text)
    assert (body["answer"], body["stopped"]) == ("pending", "wait_limit")
    assert body["handle"]
    assert (final.is_error, final.waited) == (True, True)
    assert len(gets(stub)) >= 1
    assert len(posts(stub)) == 1


def test_the_decision_comes_on_a_new_connection_after_a_restart_of_the_gate(
    waiting, log
):
    stub, start_gate = waiting
    port = worker_port()
    outcome = {}

    def run(url):
        try:
            outcome["answer"] = asyncio.run(
                send_through(url, poll_interval=0.1, wait_limit=30)
            )
        except BaseException as error:  # noqa: BLE001
            outcome["error"] = error

    with start_gate(name="first", port=port) as url:
        thread = threading.Thread(target=run, args=(url,), daemon=True)
        thread.start()
        wait_until(lambda: gets(stub))
    wait_until(lambda: LOST in log.messages)
    stub.set_route("GET", "/calls/42/", 200, DECLINED)
    stub.set_route("POST", "/calls/", 422, {"error": "unknown_requester"})
    with start_gate(name="second", port=port):
        thread.join(timeout=30)

    assert not thread.is_alive()
    assert "error" not in outcome
    assert json.loads(outcome["answer"].text) == {
        "answer": "no",
        "reason": "declined",
    }
    assert len(posts(stub)) == 1


def test_a_wait_goes_on_while_reststroke_does_not_answer_the_key_check(waiting, log):
    stub, start_gate = waiting

    async def run(url):
        call = asyncio.create_task(send_through(url, poll_interval=0.1, wait_limit=30))
        await wait_until_async(lambda: gets(stub))
        stub.set_route("POST", "/agents/check/", 500, {})
        await wait_until_async(lambda: LOST in log.messages)
        stub.set_route("GET", "/calls/42/", 200, DECLINED)
        stub.set_route("POST", "/agents/check/", 200, {"answer": "yes"})
        return await call

    with start_gate() as url:
        final = asyncio.run(run(url))

    assert json.loads(final.text) == {"answer": "no", "reason": "declined"}
    assert len(posts(stub)) == 1


@pytest.mark.parametrize(
    ("check", "good", "bad"),
    [
        (poll_interval_value, POLL_INTERVAL_MAX, POLL_INTERVAL_MAX + 0.001),
        (poll_interval_value, 0.001, 0),
        (wait_limit_value, WAIT_LIMIT_MAX, WAIT_LIMIT_MAX + 1),
        (wait_limit_value, 0.001, 0),
    ],
    ids=["poll-high", "poll-low", "limit-high", "limit-low"],
)
def test_a_poll_interval_or_wait_limit_out_of_range_is_refused(check, good, bad):
    assert check(good) == good
    with pytest.raises(ValueError, match=check.__name__.removesuffix("_value")):
        check(bad)


@pytest.mark.parametrize(
    ("error", "lost"),
    [
        (MCPError(CONNECTION_CLOSED, "closed"), True),
        (MCPError(408, "timeout"), True),
        (httpx2.ConnectError("refused"), True),
        (RuntimeError("Client failed to connect: refused"), True),
        (MCPError(INTERNAL_ERROR, "refused by the gate"), False),
        (RuntimeError("another failure"), False),
        (ValueError("not a connection error"), False),
    ],
    ids=[
        "mcp-closed",
        "mcp-timeout",
        "transport-error",
        "failed-to-connect",
        "mcp-internal-error",
        "other-runtime-error",
        "other-error",
    ],
)
def test_only_a_lost_connection_is_told_from_a_refusal_or_another_error(error, lost):
    assert is_lost(error) is lost


def test_a_lost_connection_on_the_first_send_is_not_sent_again():
    connection = FakeConnection(httpx2.ReadError("lost"))

    with pytest.raises(httpx2.ReadError):
        asyncio.run(send_call(connection, TOOL, {}, **SENDING))

    assert connection.requests == [TOOL]


@pytest.mark.parametrize("status", [502, 503, 504])
def test_a_wait_asks_again_on_a_status_that_says_to_ask_later(status, log):
    gate = HttpGate({TOOL: [said(PENDING)], ANSWER_TOOL: [status, said(DECLINED)]})

    final = send_on(gate.transport)

    assert json.loads(final.text) == DECLINED
    assert gate.calls() == [TOOL, ANSWER_TOOL, ANSWER_TOOL]
    assert log.messages.count(LOST) == 1
    assert len(gate.clients) == 1


def test_a_wait_asks_again_when_the_new_connection_gets_a_status_that_says_so(log):
    gate = HttpGate(
        {
            TOOL: [said(PENDING)],
            ANSWER_TOOL: [httpx2.ReadError("cut"), said(DECLINED)],
            "initialize": [WORKING["initialize"], 503],
        }
    )

    final = send_on(gate.transport)

    assert json.loads(final.text) == DECLINED
    assert gate.calls() == [TOOL, ANSWER_TOOL, ANSWER_TOOL]
    assert log.messages.count(LOST) == 2


@pytest.mark.parametrize("status", [401, 403, 500])
def test_another_status_ends_a_wait_at_the_first_try(status):
    gate = HttpGate({TOOL: [said(PENDING)], ANSWER_TOOL: [status, said(DECLINED)]})

    with pytest.raises(MCPError) as caught:
        send_on(gate.transport)

    assert caught.value.code == INTERNAL_ERROR
    assert gate.calls() == [TOOL, ANSWER_TOOL]


@pytest.mark.parametrize(
    ("outcomes", "calls"),
    [
        pytest.param({TOOL: [503]}, [TOOL], id="at-the-call"),
        pytest.param({"initialize": [503]}, [], id="at-the-opening"),
    ],
)
def test_a_first_send_that_gets_a_503_is_not_sent_again(outcomes, calls):
    gate = HttpGate(outcomes)

    with pytest.raises(MCPError) as caught:
        send_on(gate.transport)

    assert caught.value.code == INTERNAL_ERROR
    assert not is_lost(caught.value)
    assert gate.calls() == calls


def test_a_503_that_lasts_past_the_wait_limit_ends_with_a_result_that_says_so():
    pending = {**PENDING, "handle": "h"}
    gate = HttpGate({TOOL: [said(pending)], ANSWER_TOOL: [503] * 1000})

    final = send_on(gate.transport, wait_limit=0.3)

    assert json.loads(final.text) == {
        "answer": "pending",
        "stopped": "wait_limit",
        "handle": "h",
    }
    assert gate.calls().count(ANSWER_TOOL) > 1


def test_a_503_after_the_answer_of_a_come_back_does_not_ask_again():
    ran = said("the result of the tool", is_error=False)
    gate = HttpGate({TOOL: [said(PENDING)], ANSWER_TOOL: [ran], "tools/list": [503]})

    with pytest.raises(MCPError):
        send_on(gate.transport)

    assert gate.calls() == [TOOL, ANSWER_TOOL]


def test_two_waits_on_one_connection_each_end_with_their_own_decision():
    both_asked = asyncio.Barrier(2)

    async def decided_for_the_second(arguments):
        await both_asked.wait()
        if arguments["handle"] == "first":
            return 503
        return said({**DECLINED, "call": "second"})

    gate = HttpGate(
        {
            ANSWER_TOOL: [
                decided_for_the_second,
                decided_for_the_second,
                said({**DECLINED, "call": "first"}),
            ]
        }
    )

    async def wait_twice(connection):
        await connection.list_tools()
        return await asyncio.gather(
            *[
                wait_for_decision(
                    connection,
                    {**PENDING, "handle": handle},
                    agent_key="key",
                    poll_interval=0.01,
                    wait_limit=10,
                )
                for handle in ("first", "second")
            ]
        )

    first, second = run_on(gate.transport, wait_twice)

    assert json.loads(first.text)["call"] == "first"
    assert json.loads(second.text)["call"] == "second"
    assert gate.calls() == [ANSWER_TOOL] * 3


def test_a_wait_leaves_the_transport_of_the_caller_unchanged():
    gate = HttpGate({TOOL: [said(PENDING)], ANSWER_TOOL: [503, said(DECLINED)]})
    before = dict(vars(gate.transport))

    send_on(gate.transport)

    assert vars(gate.transport) == before


def test_a_transport_with_no_factory_keeps_its_auth_and_no_read_limit():
    read_limits = []

    class Auth(httpx2.Auth):
        def auth_flow(self, request):
            read_limits.append(request.extensions["timeout"]["read"])
            request.headers["Authorization"] = "Bearer of-the-run"
            yield request

    with StubReststroke() as stub, pytest.raises(MCPError):
        run_on(
            StreamableHttpTransport(stub.url, auth=Auth()),
            lambda connection: connection.list_tools(),
        )

    sent = [request["headers"]["authorization"] for request in stub.requests]
    assert set(sent) == {"Bearer of-the-run"}
    assert set(read_limits) == {None}


def test_a_transport_with_no_factory_keeps_its_verify():
    class Trust(ssl.SSLContext):
        def wrap_bio(self, *args, **kwargs):
            raise ssl.SSLError("checked by the caller")

    with StubReststroke() as stub:
        transport = StreamableHttpTransport(
            stub.url.replace("http://", "https://"),
            verify=Trust(ssl.PROTOCOL_TLS_CLIENT),
        )
        with pytest.raises(RuntimeError, match="checked by the caller"):
            run_on(transport, lambda connection: connection.list_tools())


def test_a_server_object_works_as_the_transport():
    server = FastMCP("gate")

    @server.tool(name=TOOL)
    def search():
        return "found"

    final = send_on(server)

    assert (final.text, final.is_error) == ("found", False)


def test_a_refusal_on_a_come_back_reaches_the_model_with_no_new_send():
    connection = FakeConnection(answer(PENDING), answer(DECLINED))

    final = asyncio.run(send_call(connection, TOOL, {}, poll_interval=0.01, **SENDING))

    assert json.loads(final.text) == DECLINED
    assert (final.is_error, final.waited) == (True, True)
    assert connection.requests == [TOOL, ANSWER_TOOL]


@pytest.mark.parametrize(
    ("seconds_to_deadline", "come_backs"),
    [(1.0, 1), (-5.0, 0)],
    ids=["soon", "already-past"],
)
def test_a_wait_ends_at_the_deadline_of_the_handle_with_a_result_that_says_so(
    seconds_to_deadline, come_backs
):
    deadline = datetime.now(UTC) + timedelta(seconds=seconds_to_deadline)
    pending = {**PENDING, "handle": "h", "deadline": deadline.isoformat()}
    connection = FakeConnection(answer(pending), *[answer(pending)] * 200)

    final = asyncio.run(
        send_call(connection, TOOL, {}, poll_interval=0.01, wait_limit=600, **SENDING)
    )

    assert json.loads(final.text) == {
        "answer": "pending",
        "stopped": "deadline",
        "handle": "h",
    }
    assert connection.requests[0] == TOOL
    assert (len(connection.requests) > 1) == bool(come_backs)
