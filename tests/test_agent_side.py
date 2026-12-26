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
from gate_helpers import DOCS_KEY, PENDING, WEB_KEY, YES, accepted
from gate_process import running_gate
from gate_servers import (
    FakeToolServer,
    RawToolServer,
    ServerGroup,
    StubReststroke,
    worker_port,
)
from mcp.shared.exceptions import MCPError
from mcp.types import CONNECTION_CLOSED, INTERNAL_ERROR
from polling import wait_until, wait_until_async
from waiting_gate import waiting_gate

from reststroke.gate import agent_side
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
RAN = {
    "content": [{"type": "text", "text": '"the result of the tool"'}],
    "isError": False,
}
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
    "notifications/cancelled": 202,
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


class Held:
    """An outcome of ``HttpGate`` that the test gives after the request came."""

    def __init__(self):
        self.asked = asyncio.Event()
        self._given = asyncio.Event()

    async def __call__(self, arguments):
        self.asked.set()
        await self._given.wait()
        return self._outcome

    def give(self, outcome):
        self._outcome = outcome
        self._given.set()


class Silent(httpx2.AsyncByteStream):
    """The body of an answer that sends a first byte, waits, then reads out.

    The first byte is a ping of an event stream, or a space in front of a JSON
    answer.
    """

    def __init__(self, wait=0.0, as_json=False):
        self.wait = wait
        self.as_json = as_json

    async def __aiter__(self):
        yield b" " if self.as_json else b": ping\n\n"
        await asyncio.sleep(self.wait)
        raise httpx2.ReadTimeout("silent")

    async def aclose(self):
        pass


class HttpGate:
    """A gate over HTTP with no server, for the real MCP client.

    ``outcomes`` maps the name of a tool, or an MCP method, to what its next
    requests get, in order: an HTTP status, an exception (the connection is
    cut), None (only this request loses its answer), an MCP result, or an async
    function that takes the arguments of the call and returns one of these, such
    as a ``Held``. A ``httpx2.ReadTimeout`` is the silence of a gate before its
    answer, a ``Silent`` the silence after its start. A request with no outcome
    left gets the one of ``WORKING``. ``requests`` holds the name of each
    request, ``read_limits`` the limit of each POST on the wait for a byte, and
    ``clients`` each HTTP client that ``transport`` opened. ``read_limit`` is the
    limit that the client of the caller gives.
    """

    def __init__(self, outcomes, read_limit=None):
        self.outcomes = {name: list(values) for name, values in outcomes.items()}
        self.requests = []
        self.read_limits = []
        self.read_limit = read_limit
        self.clients = []
        self.transport = StreamableHttpTransport(
            "http://gate.example/mcp", auth="key", httpx_client_factory=self._open
        )

    def _open(self, **options):
        options["timeout"] = httpx2.Timeout(30.0, read=self.read_limit)
        mock = httpx2.MockTransport(self._answer)
        self.clients.append(httpx2.AsyncClient(transport=mock, **options))
        return self.clients[-1]

    async def _answer(self, request):
        if request.method != "POST":
            return httpx2.Response(405)
        self.read_limits.append(request.extensions["timeout"]["read"])
        message = json.loads(request.content)
        name, params = message["method"], message.get("params", {})
        if name == "tools/call":
            name = params["name"]
        self.requests.append(name)
        left = self.outcomes.get(name)
        outcome = left.pop(0) if left else WORKING[name]
        if callable(outcome):
            outcome = await outcome(params.get("arguments"))
        if isinstance(outcome, Exception):
            raise outcome
        if isinstance(outcome, int):
            return httpx2.Response(outcome, json={"error": "no_answer"})
        if isinstance(outcome, Silent):
            kind = "application/json" if outcome.as_json else "text/event-stream"
            return httpx2.Response(200, headers={"Content-Type": kind}, stream=outcome)
        if outcome is None:
            return httpx2.Response(200, headers={"Content-Type": "text/event-stream"})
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


async def send_through(url, tool=TOOL, arguments=None, **options):
    connection = GateConnection(StreamableHttpTransport(url, auth="key"))
    try:
        return await send_call(
            connection, tool, arguments or {"query": "leave"}, **SENDING, **options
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


async def first_and_second_client(url, arguments):
    """Give the gate a tool list to another client, then call with a new one."""
    first = GateConnection(StreamableHttpTransport(url, auth="key"))
    try:
        await first.list_tools()
        return await send_through(url, "docs_marked", arguments)
    finally:
        await first.close()


def test_a_call_with_a_marked_argument_passes_as_the_first_call_of_a_new_client(
    tmp_path,
):
    arguments = {"region": "été"}
    group = ServerGroup()
    try:
        with StubReststroke() as stub, RawToolServer("docs", DOCS_KEY) as docs:
            web = group.start(FakeToolServer("web", WEB_KEY))
            stub.set_route("POST", "/agents/check/", 200, {"answer": "yes"})
            stub.set_route("POST", "/calls/", 201, YES)
            stub.set_route("GET", "/calls/42/", 200, accepted("docs_marked", arguments))
            stub.set_route("POST", "/calls/42/forward/", 200, YES)
            with running_gate(tmp_path, stub.url, docs, web) as url:
                final = asyncio.run(first_and_second_client(url, arguments))
    finally:
        group.stop_all()

    assert (final.text, final.is_error) == ("ran marked", False)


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
        pytest.param({"tools/list": [503]}, [], id="at-the-list"),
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


MAY_HAVE_RUN = {
    "answer": "no",
    "error": "may_have_run",
    "next": (
        "This is not a refusal. The call may have run. Do not send it again "
        "before a person has checked in the tool whether it ran."
    ),
}


def test_a_wait_asks_again_when_the_gate_is_silent_before_its_answer(log):
    gate = HttpGate(
        {
            TOOL: [said(PENDING)],
            ANSWER_TOOL: [httpx2.ReadTimeout("silent"), said(DECLINED)],
        }
    )

    final = send_on(gate.transport)

    assert json.loads(final.text) == DECLINED
    assert gate.calls() == [TOOL, ANSWER_TOOL, ANSWER_TOOL]
    assert log.messages.count(LOST) == 1


def test_a_wait_asks_again_when_its_new_connection_goes_silent_while_it_opens():
    gate = HttpGate(
        {
            TOOL: [said(PENDING)],
            ANSWER_TOOL: [httpx2.ReadError("cut"), said(DECLINED)],
            "initialize": [WORKING["initialize"], Silent()],
        }
    )

    final = send_on(gate.transport)

    assert json.loads(final.text) == DECLINED
    assert gate.calls() == [TOOL, ANSWER_TOOL, ANSWER_TOOL]


def test_a_wait_that_goes_silent_in_the_answer_says_that_the_call_may_have_run():
    gate = HttpGate({TOOL: [said(PENDING)], ANSWER_TOOL: [Silent(), said(DECLINED)]})

    final = send_on(gate.transport)

    assert json.loads(final.text) == MAY_HAVE_RUN
    assert (final.is_error, final.waited) == (True, True)
    assert gate.calls() == [TOOL, ANSWER_TOOL]


def test_a_silence_past_the_wait_limit_ends_with_the_handle_not_with_may_have_run():
    pending = {**PENDING, "handle": "h"}
    gate = HttpGate({TOOL: [said(pending)], ANSWER_TOOL: [Silent(wait=0.3)]})

    final = send_on(gate.transport, wait_limit=0.1)

    assert json.loads(final.text) == {
        "answer": "pending",
        "stopped": "wait_limit",
        "handle": "h",
    }


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        pytest.param(
            {"call": "42", "answer": "no", "reason": ""},
            MAY_HAVE_RUN,
            id="empty-reason",
        ),
        pytest.param(DECLINED, DECLINED, id="a-reason"),
        pytest.param(
            {"answer": "no", "error": "no_answer"},
            {"answer": "no", "error": "no_answer"},
            id="no-answer",
        ),
    ],
)
def test_a_wait_never_gives_a_no_with_an_empty_reason(body, expected):
    gate = HttpGate({TOOL: [said(PENDING)], ANSWER_TOOL: [said(body)]})

    final = send_on(gate.transport)

    assert json.loads(final.text) == expected
    assert final.is_error


@pytest.mark.parametrize(
    ("read_limit", "expected"),
    [
        pytest.param(None, 7.5, id="none-given"),
        pytest.param(11.0, 11.0, id="of-the-caller"),
    ],
)
def test_a_post_gets_the_silence_limit_unless_the_caller_gave_one(
    monkeypatch, read_limit, expected
):
    monkeypatch.setattr(agent_side, "SILENCE_LIMIT", 7.5)
    gate = HttpGate({TOOL: [said(PENDING)], ANSWER_TOOL: [said(DECLINED)]}, read_limit)

    send_on(gate.transport)

    assert set(gate.read_limits) == {expected}


@pytest.mark.parametrize(
    "silence",
    [
        pytest.param(httpx2.ReadTimeout("silent"), id="before-the-answer"),
        pytest.param(Silent(as_json=True), id="in-a-json-answer"),
    ],
)
def test_a_request_that_goes_silent_leaves_the_others_on_its_client_alone(silence):
    gate = HttpGate({TOOL: [silence, RAN]})

    async def two_sends(connection):
        meta = {"agent_key": "key"}
        return await asyncio.gather(
            connection.call_tool(TOOL, {}, meta),
            connection.call_tool(TOOL, {}, meta),
            return_exceptions=True,
        )

    first, second = run_on(gate.transport, two_sends)

    assert is_lost(first)
    assert second.content[0].text == '"the result of the tool"'
    assert len(gate.clients) == 1


@pytest.mark.parametrize(
    "outcomes",
    [
        pytest.param({TOOL: [RAN]}, id="first-send"),
        pytest.param({TOOL: [said(PENDING)], ANSWER_TOOL: [RAN]}, id="come-back"),
    ],
)
def test_a_result_reaches_the_program_when_the_gate_answers_no_request_after_it(
    outcomes,
):
    gate = HttpGate({**outcomes, "tools/list": [WORKING["tools/list"], 503, 503]})

    final = send_on(gate.transport)

    assert (final.text, final.is_error) == ('"the result of the tool"', False)
    assert gate.requests.count("tools/list") == 1


def test_a_result_that_breaks_its_output_schema_reaches_the_program():
    tool = {
        "name": TOOL,
        "inputSchema": {"type": "object"},
        "outputSchema": {
            "type": "object",
            "properties": {"n": {"type": "integer"}},
            "required": ["n"],
        },
    }
    gate = HttpGate({TOOL: [RAN], "tools/list": [{"tools": [tool]}]})

    final = send_on(gate.transport)

    assert (final.text, final.is_error) == ('"the result of the tool"', False)


@pytest.mark.parametrize(
    ("lists_first", "outcomes"),
    [
        pytest.param(True, {TOOL: [RAN]}, id="the-program-listed"),
        pytest.param(
            False,
            {TOOL: [said(PENDING)], ANSWER_TOOL: [said(DECLINED)]},
            id="a-call-and-its-come-back",
        ),
    ],
)
def test_a_client_lists_the_tools_once_and_before_its_first_call(lists_first, outcomes):
    gate = HttpGate(outcomes)

    async def send(connection):
        if lists_first:
            await connection.list_tools()
        return await send_call(
            connection, TOOL, {}, poll_interval=0.01, wait_limit=10, **SENDING
        )

    run_on(gate.transport, send)

    assert gate.requests.count("tools/list") == 1
    assert gate.requests.index("tools/list") < gate.requests.index(TOOL)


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


def start_call(connection):
    """Start one call of ``TOOL`` in a task of its own."""
    return asyncio.create_task(connection.call_tool(TOOL, {}, {}))


def test_requests_that_start_together_share_one_client_that_close_closes():
    gate = HttpGate({})

    async def three_lists(connection):
        await asyncio.gather(*[connection.list_tools() for _ in range(3)])

    run_on(gate.transport, three_lists)

    assert gate.requests.count("tools/list") == 3
    assert [client.is_closed for client in gate.clients] == [True]


def test_a_late_loss_on_the_old_client_does_not_cut_a_call_on_the_new_one():
    old_call, new_call = Held(), Held()
    gate = HttpGate({TOOL: [old_call, None, new_call]})

    async def lose_the_old_client_twice(connection):
        old = start_call(connection)
        await old_call.asked.wait()
        await asyncio.wait([start_call(connection)])
        new = start_call(connection)
        await new_call.asked.wait()
        old_call.give(None)
        await wait_until_async(lambda: gate.clients[0].is_closed)
        new_call.give(said("found", is_error=False))
        return await asyncio.gather(old, new, return_exceptions=True)

    old, new = run_on(gate.transport, lose_the_old_client_twice)

    assert is_lost(old)
    assert new.content[0].text == '"found"'
    assert [client.is_closed for client in gate.clients] == [True, True]


def test_a_call_on_a_client_that_another_call_finds_lost_still_gets_its_answer():
    slow_call = Held()
    gate = HttpGate({TOOL: [slow_call, None]})

    async def lose_one_of_two(connection):
        slow = start_call(connection)
        await slow_call.asked.wait()
        await asyncio.wait([start_call(connection)])
        slow_call.give(said("found", is_error=False))
        result = await slow
        await wait_until_async(lambda: gate.clients[0].is_closed)
        return result

    result = run_on(gate.transport, lose_one_of_two)

    assert result.content[0].text == '"found"'


def test_a_request_opens_a_client_after_an_opening_that_failed():
    gate = HttpGate({"initialize": [500], TOOL: [said("found", is_error=False)]})

    async def fail_then_call(connection):
        together = [start_call(connection), start_call(connection)]
        failed = await asyncio.gather(*together, return_exceptions=True)
        return failed, await start_call(connection)

    failed, result = run_on(gate.transport, fail_then_call)

    assert [type(error) for error in failed] == [MCPError, MCPError]
    assert result.content[0].text == '"found"'
    assert gate.calls() == [TOOL]
    assert [client.is_closed for client in gate.clients] == [True, True]


def test_a_request_opens_a_client_after_an_opening_that_was_cancelled():
    opening = Held()
    gate = HttpGate({"initialize": [opening], TOOL: [said("found", is_error=False)]})

    async def cancel_then_call(connection):
        cancelled = start_call(connection)
        await opening.asked.wait()
        cancelled.cancel()
        return await start_call(connection)

    result = run_on(gate.transport, cancel_then_call)

    assert result.content[0].text == '"found"'
    assert gate.calls() == [TOOL]
    assert [client.is_closed for client in gate.clients] == [True, True]


def test_a_cancel_of_the_first_request_does_not_cut_the_opening_for_another():
    opening = Held()
    gate = HttpGate({"initialize": [opening], TOOL: [said("found", is_error=False)]})

    async def cancel_the_first(connection):
        first, second = start_call(connection), start_call(connection)
        await opening.asked.wait()
        first.cancel()
        await asyncio.wait([first])
        opening.give(WORKING["initialize"])
        return await second

    result = run_on(gate.transport, cancel_the_first)

    assert result.content[0].text == '"found"'
    assert len(gate.clients) == 1


def test_a_close_during_an_opening_ends_the_request_and_leaves_no_client_open():
    opening = Held()
    gate = HttpGate({"initialize": [opening]})

    async def close_during_the_opening(connection):
        call = start_call(connection)
        await opening.asked.wait()
        await connection.close()
        closed = [client.is_closed for client in gate.clients]
        return closed, await asyncio.gather(call, return_exceptions=True)

    closed, [error] = run_on(gate.transport, close_during_the_opening)

    assert closed == [True]
    assert is_lost(error)
    assert gate.calls() == []


def test_a_wait_goes_on_with_a_new_client_after_a_close():
    asked = Held()
    gate = HttpGate({TOOL: [said(PENDING)], ANSWER_TOOL: [asked, said(DECLINED)]})

    async def close_during_the_wait(connection):
        wait = asyncio.create_task(
            send_call(connection, TOOL, {}, **SENDING, poll_interval=0.01)
        )
        await asked.asked.wait()
        await connection.close()
        return await wait

    final = run_on(gate.transport, close_during_the_wait)

    assert json.loads(final.text) == DECLINED
    assert gate.calls() == [TOOL, ANSWER_TOOL, ANSWER_TOOL]
    assert [client.is_closed for client in gate.clients] == [True, True]


def test_a_wait_leaves_the_transport_of_the_caller_unchanged():
    gate = HttpGate({TOOL: [said(PENDING)], ANSWER_TOOL: [503, said(DECLINED)]})
    before = dict(vars(gate.transport))

    send_on(gate.transport)

    assert vars(gate.transport) == before


def test_a_transport_with_no_factory_keeps_its_auth_and_gets_the_silence_limit():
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
    assert set(read_limits) == {agent_side.SILENCE_LIMIT}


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


@pytest.fixture
def slow_server(monkeypatch):
    """A tool server that is slow, and a silence limit shorter than its delay."""
    monkeypatch.setattr(agent_side, "SILENCE_LIMIT", 0.3)
    with RawToolServer("slow", DOCS_KEY) as server:
        server.taking = 1.0
        yield server


async def send_to(server, tool, **options):
    connection = GateConnection(StreamableHttpTransport(server.url, auth="key"))
    try:
        async with asyncio.timeout(15):
            return await send_call(
                connection, tool, {}, **SENDING, poll_interval=0.01, **options
            )
    finally:
        await connection.close()


@pytest.mark.parametrize("tool", ["mute", "quiet"])
def test_a_gate_that_says_nothing_ends_the_first_send_with_a_lost_connection(
    slow_server, tool
):
    with pytest.raises(MCPError) as caught:
        asyncio.run(send_to(slow_server, tool))

    assert is_lost(caught.value)
    assert [call["tool"] for call in slow_server.calls] == [tool]


def test_a_tool_that_sends_its_lines_gives_its_result_past_the_silence_limit(
    slow_server,
):
    final = asyncio.run(send_to(slow_server, "lines"))

    assert (final.text, final.is_error) == ("ran lines", False)


def test_a_come_back_that_sends_its_lines_past_both_limits_gives_its_result(
    slow_server,
):
    slow_server.acts_as = {ANSWER_TOOL: "lines"}
    pending = {"answer": "pending", "handle": "h"}

    async def wait():
        connection = GateConnection(
            StreamableHttpTransport(slow_server.url, auth="key")
        )
        try:
            async with asyncio.timeout(15):
                return await wait_for_decision(
                    connection,
                    pending,
                    agent_key="key",
                    poll_interval=0.01,
                    wait_limit=0.5,
                )
        finally:
            await connection.close()

    final = asyncio.run(wait())

    assert final.text == "ran reststroke-answer"
