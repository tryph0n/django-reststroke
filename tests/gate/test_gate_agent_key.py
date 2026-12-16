import asyncio
import logging
import sys
import time

import pytest
from fastmcp import FastMCP
from gate_helpers import AGENT_AUTH, FIELDS, make_config
from gate_keys import GATE_KEY
from scripted_agent.script import play
from test_gate_config import write_config
from test_gate_host_check import MODERN, TOOL_LIST, post, reached_nothing

from reststroke.gate.__main__ import main
from reststroke.gate.agent_key import AgentKeyMiddleware
from reststroke.gate.revisions import RevisionMiddleware

KEY = FIELDS["agent_key"]
CHECK = ("POST", "/agents/check/")


def list_tools(config, auth=AGENT_AUTH, host="127.0.0.1:8100"):
    return post(config, TOOL_LIST, host, headers=MODERN, auth=auth)


def tool_names(answer):
    return {tool["name"] for tool in answer.json()["result"]["tools"]}


def test_the_scheme_of_the_header_is_read_in_any_case(stub, docs, web):
    config = make_config(stub.url, docs, web)

    answer = list_tools(config, {"Authorization": f"bearer {KEY}"})

    assert answer.status_code == 200
    assert "docs_search" in tool_names(answer)
    (check,) = stub.requests
    assert (check["method"], check["path"]) == ("POST", "/reststroke/agents/check/")
    assert check["body"] == {"agent_key": KEY}
    assert check["headers"]["authorization"] == f"Bearer {GATE_KEY}"


def test_each_request_is_checked_again(stub, docs, web):
    config = make_config(stub.url, docs, web)

    list_tools(config)
    list_tools(config)

    assert len(stub.requests) == 2


@pytest.mark.parametrize(
    "auth",
    [{}, {"Authorization": "Basic dXNlcjpwdw=="}, {"Authorization": "Bearer "}],
    ids=["no header", "other scheme", "empty key"],
)
def test_a_request_with_no_bearer_key_gets_401_and_reststroke_is_not_asked(
    stub, docs, web, auth, caplog
):
    config = make_config(stub.url, docs, web)

    with caplog.at_level(logging.WARNING):
        answer = list_tools(config, auth)

    assert answer.status_code == 401
    assert answer.headers["WWW-Authenticate"] == "Bearer"
    assert answer.json() == {"error": "unauthorized"}
    assert reached_nothing(stub, docs, web)
    assert "no agent key" in caplog.text
    assert "dXNlcjpwdw==" not in caplog.text


def test_an_unknown_key_gets_401(stub, docs, web, caplog):
    stub.set_route(*CHECK, 403, {"error": "unknown_agent"})
    config = make_config(stub.url, docs, web)

    with caplog.at_level(logging.WARNING):
        answer = list_tools(config)

    assert answer.status_code == 401
    assert answer.headers["WWW-Authenticate"] == "Bearer"
    assert answer.json() == {"error": "unauthorized"}
    assert "refused the agent key" in caplog.text
    assert KEY not in caplog.text
    assert not docs.methods + web.methods
    assert not stub.reports


def test_a_disabled_agent_gets_403_and_no_tool_server_is_asked(stub, docs, web, caplog):
    stub.set_route(*CHECK, 200, {"answer": "no", "reason": "agent_disabled"})
    config = make_config(stub.url, docs, web)

    with caplog.at_level(logging.WARNING):
        answer = list_tools(config)

    assert answer.status_code == 403
    assert answer.json() == {"error": "agent_disabled"}
    assert "WWW-Authenticate" not in answer.headers
    assert "disabled" in caplog.text
    assert KEY not in caplog.text
    assert not docs.methods + web.methods
    assert not stub.reports


@pytest.mark.parametrize(
    ("status", "body", "delay"),
    [
        (200, {"answer": "yes"}, 1.0),
        (500, {}, 0),
        (401, {"error": "unknown_gate"}, 0),
        (400, {"error": "invalid_json"}, 0),
        (400, {"error": "unknown_agent"}, 0),
        (422, {"error": "invalid_field"}, 0),
        (200, {"answer": "pending"}, 0),
        (200, {"answer": "no", "reason": "other"}, 0),
        (200, ["yes"], 0),
        (200, b"not json", 0),
    ],
    ids=[
        "after the time limit",
        "500",
        "unknown_gate",
        "other 400",
        "unknown_agent with the old 400",
        "422",
        "other answer",
        "other reason",
        "not an object",
        "not json",
    ],
)
def test_no_usable_answer_from_reststroke_gets_503_and_reaches_no_session(
    stub, docs, web, caplog, status, body, delay
):
    stub.set_route(*CHECK, status, body, delay=delay)
    config = make_config(stub.url, docs, web, time_limit=0.3)

    with caplog.at_level(logging.WARNING):
        answer = list_tools(config)

    assert answer.status_code == 503
    assert answer.json() == {"error": "no_answer"}
    assert "WWW-Authenticate" not in answer.headers
    assert "no answer from reststroke" in caplog.text
    assert KEY not in caplog.text
    assert not docs.methods + web.methods
    assert not stub.reports


def test_a_request_cancelled_while_the_gate_waits_reaches_no_session(stub, docs, web):
    stub.set_route(*CHECK, 200, {"answer": "yes"}, delay=0.5)
    config = make_config(stub.url, docs, web)
    reached = []

    async def app(scope, receive, send):
        reached.append(scope)

    middleware = AgentKeyMiddleware(app, config)
    scope = {"type": "http", "headers": [(b"authorization", f"Bearer {KEY}".encode())]}

    async def run():
        task = asyncio.create_task(middleware(scope, None, None))
        deadline = time.monotonic() + 5
        while not stub.requests and time.monotonic() < deadline:
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await asyncio.sleep(0.6)
        assert not reached
        stub.set_route(*CHECK, 200, {"answer": "yes"})
        await middleware(scope, None, None)

    asyncio.run(run())

    assert len(reached) == 1
    assert len(stub.requests) == 2


def test_the_start_passes_the_key_check_before_the_revision_check(
    tmp_path, monkeypatch
):
    path = write_config(tmp_path)
    monkeypatch.setattr(sys, "argv", ["reststroke.gate", str(path)])
    runs = []
    monkeypatch.setattr(FastMCP, "run", lambda self, **kwargs: runs.append(kwargs))

    main()

    (kwargs,) = runs
    first, second = kwargs["middleware"]
    assert first[0] is AgentKeyMiddleware
    assert second[0] is RevisionMiddleware


@pytest.mark.parametrize(
    ("status", "body"),
    [(403, {"error": "unknown_agent"}), (500, {})],
)
def test_the_scripted_agent_logs_a_refusal_of_the_gate_and_returns(
    stub, gate_url, caplog, status, body
):
    stub.set_route(*CHECK, status, body)

    with caplog.at_level(logging.INFO, logger="scripted_agent.script"):
        outcomes = asyncio.run(play(gate_url, "run", 0.1, 0))

    assert outcomes == []
    assert len(caplog.records) == 1
    assert "Refus de la porte" in caplog.text
