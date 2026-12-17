import ast
import asyncio
import json
import logging
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from demo_servers import running_tools
from gate_helpers import PENDING
from gate_process import running_gate
from gate_servers import closed_port

pytest.importorskip("langgraph", reason="run with `uv run --locked --group example`")

import langgraph_agent
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph_agent.agent import run_agent
from langgraph_agent.gate_calls import (
    POLL_INTERVAL_MAX,
    WAIT_LIMIT_MAX,
    poll_interval_value,
    wait_limit_value,
)
from langgraph_agent.scripted_model import LIST_TOOL, ScriptedChatModel
from pydantic import Field

pytestmark = pytest.mark.django_db(transaction=True)

DECLINED = {"call": "42", "answer": "no", "reason": "declined"}
LOST = "The gate does not answer: asking again with the same handle"


class ListOnlyModel(ScriptedChatModel):
    """Asks for the list of customers, then stops; counts its turns."""

    turns: list = Field(default_factory=list)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        self.turns.append(len(messages))
        if any(isinstance(m, ToolMessage) for m in messages):
            message = AIMessage("done")
        else:
            call = {"name": LIST_TOOL, "args": {}, "id": "call-1"}
            message = AIMessage("", tool_calls=[call])
        return ChatResult(generations=[ChatGeneration(message=message)])


@pytest.fixture
def tools(monkeypatch):
    with running_tools(monkeypatch) as server:
        yield server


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
                    agent_key="demo-agent-key-not-a-secret",
                    requester="alice@entreprise.example",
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


def wait_until(condition):
    deadline = time.monotonic() + 15
    while not condition():
        assert time.monotonic() < deadline
        time.sleep(0.02)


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


def test_a_wait_past_the_deadline_of_the_handle_ends_with_a_result_that_says_so(
    stub, docs, web, tools, tmp_path
):
    soon = (datetime.now(UTC) + timedelta(seconds=2)).isoformat()
    stub.set_route("POST", "/calls/", 201, PENDING | {"deadline": soon})
    stub.set_route("GET", "/calls/42/", 200, PENDING)
    model = ListOnlyModel(turns=[])

    with running_gate(
        tmp_path, stub.url, docs, web, extra_servers={"billing": tools}
    ) as url:
        started = time.monotonic()
        messages = asyncio.run(
            run_agent(
                url,
                agent_key="demo-agent-key-not-a-secret",
                requester="alice@entreprise.example",
                run_id="run1",
                model=model,
                poll_interval=0.1,
                wait_limit=600,
            )
        )

    assert json.loads(tool_answer(messages))["stopped"] == "deadline"
    assert time.monotonic() - started < 10
    assert len(model.turns) == 2
    assert len(posts(stub)) == 1


def test_a_wait_past_the_wait_limit_ends_with_a_result_that_says_so(
    stub, docs, web, tools, tmp_path
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("GET", "/calls/42/", 200, PENDING)
    model = ListOnlyModel(turns=[])

    with running_gate(
        tmp_path, stub.url, docs, web, extra_servers={"billing": tools}
    ) as url:
        messages = asyncio.run(
            run_agent(
                url,
                agent_key="demo-agent-key-not-a-secret",
                requester="alice@entreprise.example",
                run_id="run1",
                model=model,
                poll_interval=0.1,
                wait_limit=0.8,
                recursion_limit=5,
            )
        )

    answer = json.loads(tool_answer(messages))
    assert (answer["answer"], answer["stopped"]) == ("pending", "wait_limit")
    assert len(gets(stub)) >= 2
    assert len(model.turns) == 2


def test_the_agent_gets_the_decision_on_a_new_connection_after_a_restart_of_the_gate(
    stub, docs, web, tools, tmp_path, log
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("GET", "/calls/42/", 200, PENDING)
    port = closed_port()
    model = ListOnlyModel(turns=[])
    options = {"poll_interval": 0.1, "wait_limit": 30}
    with running_gate(
        tmp_path,
        stub.url,
        docs,
        web,
        name="first",
        port=port,
        extra_servers={"billing": tools},
    ) as url:
        agent = Agent(url, model, **options)
        wait_until(lambda: gets(stub))
    wait_until(lambda: LOST in log.messages)
    stub.set_route("GET", "/calls/42/", 200, DECLINED)
    stub.set_route("POST", "/calls/", 422, {"error": "unknown_requester"})
    with running_gate(
        tmp_path,
        stub.url,
        docs,
        web,
        name="second",
        port=port,
        extra_servers={"billing": tools},
    ):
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


@pytest.mark.parametrize("module", ["gate_calls", "connection"])
def test_the_modules_that_send_and_wait_import_no_agent_framework(module):
    source = Path(langgraph_agent.__file__).with_name(f"{module}.py").read_text()
    imported = {
        name.split(".")[0]
        for node in ast.walk(ast.parse(source))
        for name in (
            [alias.name for alias in node.names]
            if isinstance(node, ast.Import)
            else [node.module or ""]
            if isinstance(node, ast.ImportFrom)
            else []
        )
    }

    assert not imported & {"langgraph", "langchain", "langchain_core"}
    assert "langgraph_agent.scripted_model" not in source
