import asyncio
import json
import logging
import subprocess
import sys
import threading
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx2
import pytest
from fastmcp.client.transports import StreamableHttpTransport
from gate_helpers import PENDING
from gate_servers import closed_port
from mcp.shared.exceptions import MCPError
from mcp.types import CONNECTION_CLOSED, INTERNAL_ERROR
from polling import wait_until
from waiting_gate import waiting_gate

from reststroke.gate.agent_side import (
    POLL_INTERVAL_MAX,
    WAIT_LIMIT_MAX,
    GateConnection,
    is_lost,
    pending_body,
    poll_interval_value,
    send_call,
    wait_limit_value,
)
from reststroke.gate.names import ANSWER_TOOL

TOOL = "docs_search"
DECLINED = {"call": "42", "answer": "no", "reason": "declined"}
LOST = "The gate does not answer: asking again with the same handle"
SENDING = {
    "agent_key": "key",
    "requester": "requester",
    "session_reference": "session",
    "origin_reference": "origin",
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
    port = closed_port()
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


@pytest.mark.parametrize(
    "refusal",
    [
        {"answer": "no", "error": "call_expired"},
        {"call": "42", "answer": "no", "reason": "declined"},
    ],
    ids=["expired", "refused-by-a-person"],
)
def test_a_refusal_on_a_come_back_reaches_the_model_with_no_new_send(refusal):
    connection = FakeConnection(answer(PENDING), answer(refusal))

    final = asyncio.run(send_call(connection, TOOL, {}, poll_interval=0.01, **SENDING))

    assert json.loads(final.text) == refusal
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
