import asyncio
import json
import logging
import subprocess
import sys
import threading
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import httpx2
import pytest
from gate_helpers import DOCS_KEY, PENDING, WEB_KEY
from gate_process import running_gate
from gate_servers import FakeToolServer, StubReststroke, closed_port
from polling import wait_until

pytest.importorskip("langgraph", reason="run with `uv run --locked --group example`")

import langgraph_agent
from langchain_core.messages import AIMessage, ToolMessage
from langgraph_agent.agent import run_agent
from langgraph_agent.gate_calls import (
    ANSWER_TOOL,
    POLL_INTERVAL_MAX,
    WAIT_LIMIT_MAX,
    poll_interval_value,
    send_call,
    wait_limit_value,
)
from langgraph_agent.scripted_model import ScriptedModel, scripted_call
from pydantic import Field

TOOL = "docs_search"
DECLINED = {"call": "42", "answer": "no", "reason": "declined"}
LOST = "The gate does not answer: asking again with the same handle"


class OneCallModel(ScriptedModel):
    """Asks for one tool, then stops; counts its turns."""

    turns: list = Field(default_factory=list)

    def script(self, messages, offered) -> AIMessage:
        self.turns.append(len(messages))
        if any(isinstance(m, ToolMessage) for m in messages):
            return AIMessage("done")
        return scripted_call(messages, offered, TOOL, {"query": "leave"})


@pytest.fixture
def stub():
    """A stand-in for reststroke, where the call of the agent waits for a person."""
    with StubReststroke() as stub:
        stub.set_route("POST", "/agents/check/", 200, {"answer": "yes"})
        stub.set_route("POST", "/calls/", 201, PENDING)
        stub.set_route("GET", "/calls/42/", 200, PENDING)
        yield stub


@pytest.fixture
def start_gate(stub, tmp_path):
    """Run a gate as a process, between the stub and two tool servers."""
    with (
        FakeToolServer("docs", DOCS_KEY) as docs,
        FakeToolServer("web", WEB_KEY) as web,
    ):
        yield partial(running_gate, tmp_path, stub.url, docs, web)


@pytest.fixture
def log(caplog):
    with caplog.at_level(logging.INFO, logger="langgraph_agent.gate_calls"):
        yield caplog


class Agent:
    """The example agent in a thread, so that the test can restart the gate."""

    def __init__(self, url, model, **options):
        self.messages = None
        self.error = None
        self.thread = threading.Thread(
            target=self._run, args=(url, model, options), daemon=True
        )
        self.thread.start()

    def _run(self, url, model, options):
        try:
            self.messages = asyncio.run(
                run_agent(
                    url,
                    agent_key="key",
                    requester="requester",
                    run_id="run1",
                    model=model,
                    **options,
                )
            )
        except BaseException as error:  # noqa: BLE001
            self.error = error

    def join(self):
        self.thread.join(timeout=30)
        assert not self.thread.is_alive()
        assert self.error is None
        return self.messages


def posts(stub):
    return [
        r
        for r in stub.requests
        if (r["method"], r["path"]) == ("POST", "/reststroke/calls/")
    ]


def gets(stub):
    return [r for r in stub.requests if r["method"] == "GET"]


def tool_answer(messages):
    return next(m.content for m in messages if isinstance(m, ToolMessage))


def test_a_wait_past_the_wait_limit_ends_with_a_result_that_says_so(stub, start_gate):
    model = OneCallModel()

    with start_gate() as url:
        messages = asyncio.run(
            run_agent(
                url,
                agent_key="key",
                requester="requester",
                run_id="run1",
                model=model,
                poll_interval=0.1,
                wait_limit=0.8,
                recursion_limit=5,
            )
        )

    answer = json.loads(tool_answer(messages))
    assert (answer["answer"], answer["stopped"]) == ("pending", "wait_limit")
    assert len(gets(stub)) >= 1
    assert len(model.turns) == 2


def test_the_agent_gets_the_decision_on_a_new_connection_after_a_restart_of_the_gate(
    stub, start_gate, log
):
    port = closed_port()
    model = OneCallModel()
    with start_gate(name="first", port=port) as url:
        agent = Agent(url, model, poll_interval=0.1, wait_limit=30)
        wait_until(lambda: gets(stub))
    wait_until(lambda: LOST in log.messages)
    stub.set_route("GET", "/calls/42/", 200, DECLINED)
    stub.set_route("POST", "/calls/", 422, {"error": "unknown_requester"})
    with start_gate(name="second", port=port):
        messages = agent.join()

    assert json.loads(tool_answer(messages)) == {
        "answer": "no",
        "reason": "declined",
    }
    assert len(posts(stub)) == 1
    assert len(model.turns) == 2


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


def test_the_modules_that_send_and_wait_load_no_agent_framework():
    code = (
        "import sys\n"
        f"sys.path.insert(0, {str(Path(langgraph_agent.__file__).parents[1])!r})\n"
        "import langgraph_agent.gate_calls, langgraph_agent.connection\n"
        "print([m for m in sys.modules if m.startswith(('langgraph.', 'langchain'))])\n"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True
    )

    assert result.stdout.strip() == "[]"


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


SENDING = {
    "agent_key": "key",
    "requester": "requester",
    "session_reference": "session",
    "origin_reference": "origin",
}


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
        send_call(
            connection,
            TOOL,
            {},
            poll_interval=0.01,
            wait_limit=600,
            **SENDING,
        )
    )

    assert json.loads(final.text) == {
        "answer": "pending",
        "stopped": "deadline",
        "handle": "h",
    }
    assert connection.requests[0] == TOOL
    assert (len(connection.requests) > 1) == bool(come_backs)
