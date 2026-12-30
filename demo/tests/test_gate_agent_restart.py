import asyncio
import logging
import threading

import pytest
from demo_gate_process import PENDING, running_gate, wait_until, worker_port
from demo_servers import running_tools
from gate_outcomes import no_answer
from mcp.shared.exceptions import MCPError
from mcp.types import CONNECTION_CLOSED
from scripted_agent import script
from scripted_agent.script import play, refusal

pytestmark = pytest.mark.django_db(transaction=True)

FIRST_TOOL = "billing_list_customer_names"
RETRY = "The gate does not answer: asking again with the same handle"
CHECK_ROUTE = ("POST", "/agents/check/")
DECLINED = {"call": "42", "answer": "no", "reason": "declined"}


@pytest.fixture
def tools(monkeypatch):
    with running_tools(monkeypatch) as server:
        yield server


@pytest.fixture
def log(caplog):
    with caplog.at_level(logging.INFO):
        yield caplog


class Agent:
    """The scripted agent in a thread, so that the test can restart the gate."""

    def __init__(self, url, **options):
        self.outcomes = None
        self.error = None
        self.thread = threading.Thread(
            target=self._run, args=(url, options), daemon=True
        )
        self.thread.start()

    def _run(self, url, options):
        try:
            self.outcomes = asyncio.run(play(url, "run1", **options))
        except BaseException as error:  # noqa: BLE001
            self.error = error

    def join(self):
        self.thread.join(timeout=30)
        assert not self.thread.is_alive()
        assert self.error is None
        return self.outcomes


def post_arrivals(stub):
    return [
        request["body"]
        for request in stub.requests
        if (request["method"], request["path"]) == ("POST", "/reststroke/calls/")
    ]


def gets(stub):
    return [request for request in stub.requests if request["method"] == "GET"]


@pytest.fixture
def waiting_call(stub):
    """A gate that answers pending to each arrival and to each come back."""
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("GET", "/calls/42/", 200, PENDING)


def test_the_agent_asks_again_on_a_new_connection_after_a_restart_of_the_gate(
    stub, docs, web, tools, tmp_path, waiting_call, log
):
    port = worker_port()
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
        agent = Agent(url, **options)
        wait_until(lambda: gets(stub))
    wait_until(lambda: RETRY in log.messages)
    before = len(gets(stub))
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
        outcomes = agent.join()

    assert [(o.step, o.answer) for o in outcomes] == [(1, "no"), (2, "no"), (4, "no")]
    assert log.messages.count(RETRY) >= 1
    assert len(gets(stub)) == before + 1
    origins = [body["origin_reference"] for body in post_arrivals(stub)]
    assert origins == [f"scripted-agent-run1-{step}" for step in (1, 2, 4)]
    assert f"Étape 1, outil {FIRST_TOOL} : no" in log.messages
    assert refusal() not in log.messages


def test_a_gate_down_past_the_wait_limit_ends_the_step_pending_then_the_run(
    stub, docs, web, tools, tmp_path, waiting_call, log
):
    options = {"poll_interval": 0.1, "wait_limit": 0.8}
    with running_gate(
        tmp_path, stub.url, docs, web, extra_servers={"billing": tools}
    ) as url:
        agent = Agent(url, **options)
        wait_until(lambda: gets(stub))

    outcomes = agent.join()

    assert outcomes == []
    assert RETRY in log.messages
    assert f"Étape 1, outil {FIRST_TOOL} : pending" in log.messages
    assert refusal() not in log.messages
    assert len(post_arrivals(stub)) == 1


def test_a_gate_that_does_not_answer_at_the_start_stops_the_run(log, closed_port):
    url = f"http://127.0.0.1:{closed_port()}/mcp"

    outcomes = asyncio.run(play(url, "run1", 0.1, 1))

    assert outcomes == []
    assert log.messages == [no_answer()]


def test_a_lost_connection_that_is_an_mcp_error_is_not_logged_as_a_refusal(
    monkeypatch, log
):
    async def lost(*args, **kwargs):
        raise MCPError(CONNECTION_CLOSED, "Connection closed")

    monkeypatch.setattr(script, "send_call", lost)

    outcomes = asyncio.run(play("http://gate.test/mcp", "run1"))

    assert outcomes == []
    assert log.messages == [no_answer()]


@pytest.mark.parametrize(
    ("status", "body"),
    [(403, {"error": "unknown_agent"}), (500, {})],
)
def test_the_scripted_agent_logs_a_refusal_of_the_gate_and_returns(
    stub, gate_url, caplog, status, body
):
    stub.set_route(*CHECK_ROUTE, status, body)

    with caplog.at_level(logging.INFO, logger="scripted_agent.script"):
        outcomes = asyncio.run(play(gate_url, "run", 0.1, 0))

    assert outcomes == []
    assert len(caplog.records) == 1
    assert "Refus de la passerelle" in caplog.text
