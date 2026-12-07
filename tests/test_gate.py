import asyncio
import json
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from datetime import UTC, datetime
from importlib.metadata import version

import pytest
from agents import agent_key, make_agent
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.urls import reverse
from fastmcp import Client
from fastmcp.client.elicitation import ElicitResult
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.exceptions import McpError
from gate_keys import GATE_KEY, gate_client
from gate_servers import FakeToolServer, StubReststroke, closed_port
from mcp.types import (
    Notification,
    ProgressNotification,
    ProgressNotificationParams,
    RootsListChangedNotification,
)
from requesters import make_requester
from tools import reviewed_tool

from reststroke.calls.decisions import FINGERPRINT_MISMATCH, decide
from reststroke.gate import pending
from reststroke.gate.config import GateConfig, ToolServer
from reststroke.gate.pending import KeptCall, PendingStore
from reststroke.gate.revisions import (
    BODY_LIMIT,
    MODERN_REVISION,
    SESSION_REVISION,
    RevisionMiddleware,
)
from reststroke.gate.server import (
    META_PREFIX,
    PENDING_NEXT,
    REQUEST_REFUSED_TEXT,
    REQUESTER_KEY,
    build_gate,
)
from reststroke.models import (
    AuditEntry,
    Call,
    Decision,
    DecisionRight,
    Rule,
    Tool,
)
from reststroke.statuses import CallStatus

DOCS_KEY = "docs-key-7f3a"
WEB_KEY = "web-key-7f3a"
REFUSAL = {"answer": "no", "error": "no_answer"}
FIELDS = {
    "agent_key": agent_key("assistant"),
    "requester": "requester",
    "session_reference": "session-7f3a",
    "origin_reference": "origin-7f3a",
    "requester_message": "text-message-7f3a",
    "justification": "text-justification-7f3a",
    "evidence": "text-evidence-7f3a",
}
META = {META_PREFIX + name: value for name, value in FIELDS.items()}
KEY_META = {META_PREFIX + "agent_key": FIELDS["agent_key"]}
ARGUMENTS = {"query": "été", "limit": 10}
RECORDED = "recorded-7f3a"
YES = {"call": "42", "answer": "yes", "requester": RECORDED}
DEADLINE = "2100-01-01T00:00:00+00:00"
PENDING = {"call": "42", "answer": "pending", "deadline": DEADLINE}
# The time of the gate at the deadline: now or past counts as past, as in
# reststroke.
AT_DEADLINE = datetime(2100, 1, 1, tzinfo=UTC)
EXPIRED = {"answer": "no", "error": "call_expired"}


@pytest.fixture
def stub():
    with StubReststroke() as stub:
        yield stub


@pytest.fixture
def docs():
    with FakeToolServer("docs", DOCS_KEY) as server:
        yield server


@pytest.fixture
def web():
    with FakeToolServer("web", WEB_KEY) as server:
        yield server


def make_config(url, docs, web, time_limit=5.0, **options):
    return GateConfig(
        reststroke_url=url,
        reststroke_key=GATE_KEY,
        time_limit=time_limit,
        servers=(
            ToolServer("docs", docs.url, DOCS_KEY),
            ToolServer("web", web.url, WEB_KEY),
        ),
        **options,
    )


def call_gate(config, tool="docs_search", arguments=ARGUMENTS, meta=META):
    async def run():
        async with Client(build_gate(config)) as client:
            return await client.call_tool(
                tool, arguments, meta=meta, raise_on_error=False
            )

    return asyncio.run(run())


def texts(result):
    return [block.text for block in result.content]


def agent_text(result):
    assert result.is_error
    return json.loads(texts(result)[0])


def tool_calls(*servers):
    return [call for server in servers for call in server.calls]


def test_no_at_arrival_gives_the_reason(stub, docs, web):
    body = {"call": "42", "answer": "no", "reason": "reason-7f3a"}
    stub.set_route("POST", "/calls/", 201, body)

    result = call_gate(make_config(stub.url, docs, web))

    assert agent_text(result) == {"answer": "no", "reason": "reason-7f3a"}
    assert tool_calls(docs, web) == []


def test_pending_at_arrival_does_not_reach_the_tool(stub, docs, web):
    paris = {**PENDING, "deadline": "2100-01-01T01:00:00+01:00"}
    stub.set_route("POST", "/calls/", 201, paris)

    result = call_gate(make_config(stub.url, docs, web))

    body = agent_text(result)
    assert body == {
        "answer": "pending",
        "handle": body["handle"],
        "deadline": DEADLINE,
        "next": PENDING_NEXT,
    }
    assert tool_calls(docs, web) == []


BAD_ARRIVALS = {
    "400-error": (400, {"error": "unknown_agent"}, 0),
    "late": (201, YES, 2),
}


@pytest.mark.parametrize("case", BAD_ARRIVALS)
def test_a_bad_or_late_answer_refuses(stub, docs, web, case):
    status, body, delay = BAD_ARRIVALS[case]
    stub.set_route("POST", "/calls/", status, body, delay=delay)
    config = make_config(stub.url, docs, web, time_limit=0.5)

    started = time.monotonic()
    result = call_gate(config)

    assert time.monotonic() - started < 1.5
    assert agent_text(result) == REFUSAL
    assert tool_calls(docs, web) == []


def test_the_tool_gets_the_exact_call(stub, docs, web):
    arguments = {
        "query": "éè中",
        "limit": 10,
        "ratio": 1.5,
        "filters": {"tags": ["a", "b"], "after": None, "deep": {"x": [1, 2.5]}},
        "tags": ["a", "b"],
    }
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)

    result = call_gate(make_config(stub.url, docs, web), arguments=arguments)

    assert not result.is_error
    assert stub.requests[0]["body"] == {
        **FIELDS,
        "server": "docs",
        "tool": "search",
        "arguments": arguments,
    }
    assert [call["arguments"] for call in docs.calls] == [arguments]
    assert web.calls == []


def test_the_tool_gets_only_the_recorded_requester_in_the_meta(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    arguments = {"query": "other-person-7f3a", "filters": {"requester": "other"}}
    meta = {
        **META,
        REQUESTER_KEY: "other-person-7f3a",
        "com.example/trace": "trace-7f3a",
    }

    result = call_gate(make_config(stub.url, docs, web), arguments=arguments, meta=meta)

    assert not result.is_error
    recorded = docs.calls[0]
    assert [key for key in recorded["meta"] if key.startswith(META_PREFIX)] == [
        REQUESTER_KEY
    ]
    assert recorded["meta"][REQUESTER_KEY] == RECORDED
    assert "com.example/trace" not in recorded["meta"]
    assert recorded["arguments"] == arguments


AGENT_META = {
    "com.example/vendor": "vendor-7f3a",
    "io.modelcontextprotocol/logLevel": "debug",
    "traceparent": "00-4bf92f3577b34da6a3c259e1e9bd6e53-00f067aa0c3b2d1c-01",
    "tracestate": "vendor=7f3a",
}


@pytest.mark.parametrize("moment", ["arrival", "come_back"])
def test_no_meta_value_of_the_agent_reaches_the_tool(stub, docs, web, moment):
    arguments = {"query": "a", "limit": 3}
    stub.set_route("POST", "/calls/", 201, YES if moment == "arrival" else PENDING)
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    session = Session(make_config(stub.url, docs, web))

    if moment == "arrival":
        session.call("docs_search", arguments, {**META, **AGENT_META})
    else:
        handle = pending_handle(session.call("docs_search", arguments, META))
        session.come_back(handle, {**KEY_META, **AGENT_META})

    recorded = docs.calls[0]
    link_meta = dict(recorded["meta"])
    link_meta.pop("progressToken", None)
    assert link_meta == {REQUESTER_KEY: RECORDED}
    assert recorded["arguments"] == arguments


@pytest.mark.parametrize("moment", ["arrival", "come_back"])
def test_a_yes_on_the_forward_without_a_requester_is_refused(stub, docs, web, moment):
    stub.set_route("POST", "/calls/", 201, YES if moment == "arrival" else PENDING)
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, {"call": "42", "answer": "yes"})
    session = Session(make_config(stub.url, docs, web))

    result = session.arrive()
    if moment == "come_back":
        result = session.come_back(pending_handle(result))

    assert agent_text(result) == REFUSAL
    assert tool_calls(docs, web) == []


def test_no_tool_key_leaves_the_gate(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    config = make_config(stub.url, docs, web)

    async def run():
        async with Client(build_gate(config)) as client:
            tools = await client.list_tools()
            result = await client.call_tool(
                "docs_search", ARGUMENTS, meta=META, raise_on_error=False
            )
            return tools, result

    tools, result = asyncio.run(run())

    assert docs.calls[0]["headers"]["authorization"] == f"Bearer {DOCS_KEY}"
    seen_by_the_agent = json.dumps([tool.model_dump(mode="json") for tool in tools])
    seen_by_the_agent += json.dumps(result.content[0].model_dump(mode="json"))
    seen_by_reststroke = json.dumps([stub.requests, stub.reports])
    seen_by_the_tools = json.dumps([docs.calls, web.calls])
    for key in (DOCS_KEY, WEB_KEY):
        assert key not in seen_by_the_agent
        assert key not in seen_by_reststroke
    assert GATE_KEY not in seen_by_the_agent
    assert GATE_KEY not in seen_by_the_tools

    other_answers = [
        {"call": "42", "answer": "no", "reason": "reason-7f3a"},
        PENDING,
        {"call": "42", "answer": "maybe"},
    ]
    for body in other_answers:
        stub.set_route("POST", "/calls/", 201, body)
        result = call_gate(config)
        assert result.is_error
        for key in (DOCS_KEY, WEB_KEY, GATE_KEY):
            assert key not in json.dumps(texts(result))
    stopped = make_config(f"http://127.0.0.1:{closed_port()}/reststroke/", docs, web)
    result = call_gate(stopped)
    assert result.is_error
    for key in (DOCS_KEY, WEB_KEY, GATE_KEY):
        assert key not in json.dumps(texts(result))
    assert len(docs.calls) == 1


@pytest.mark.parametrize(
    "field", ["agent_key", "requester", "session_reference", "origin_reference"]
)
def test_a_missing_field_is_refused_before_reststroke(stub, docs, web, field):
    stub.set_route("POST", "/calls/", 201, YES)
    meta = {key: value for key, value in META.items() if key != META_PREFIX + field}

    result = call_gate(make_config(stub.url, docs, web), meta=meta)

    assert agent_text(result) == {
        "answer": "no",
        "error": "missing_field",
        "field": field,
    }
    assert stub.requests == stub.reports == []
    assert tool_calls(docs, web) == []


@pytest.mark.parametrize("field", ["agent_key"])
def test_an_empty_field_is_refused_before_reststroke(stub, docs, web, field):
    stub.set_route("POST", "/calls/", 201, YES)
    meta = {**META, META_PREFIX + field: ""}

    result = call_gate(make_config(stub.url, docs, web), meta=meta)

    assert agent_text(result) == {
        "answer": "no",
        "error": "missing_field",
        "field": field,
    }
    assert stub.requests == []
    assert tool_calls(docs, web) == []


def test_an_unknown_requester_looks_like_a_requester_outside_the_list(stub, docs, web):
    refused = {"call": "42", "answer": "no", "reason": "not_allowed"}
    stub.set_route("POST", "/calls/", 201, refused)
    outside = agent_text(call_gate(make_config(stub.url, docs, web)))
    stub.set_route("POST", "/calls/", 400, {"error": "unknown_requester"})

    unknown = agent_text(call_gate(make_config(stub.url, docs, web)))

    assert unknown == outside == {"answer": "no", "reason": "not_allowed"}


def test_the_gate_runs_as_a_process(stub, docs, web, tmp_path):
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    port = closed_port()
    (tmp_path / "docs_key").write_text(DOCS_KEY + "\n")
    (tmp_path / "web_key").write_text(WEB_KEY + "\n")
    (tmp_path / "gate_key").write_text(GATE_KEY + "\n")
    (tmp_path / "gate.toml").write_text(
        f'reststroke_url = "{stub.url}"\n'
        'reststroke_key_file = "gate_key"\n'
        f"port = {port}\n"
        f'[servers.docs]\nurl = "{docs.url}"\nkey_file = "docs_key"\n'
        f'[servers.web]\nurl = "{web.url}"\nkey_file = "web_key"\n'
    )
    log = (tmp_path / "gate.log").open("w")
    process = subprocess.Popen(
        [sys.executable, "-m", "reststroke.gate", str(tmp_path / "gate.toml")],
        stdout=log,
        stderr=subprocess.STDOUT,
    )

    async def run():
        transport = StreamableHttpTransport(
            f"http://127.0.0.1:{port}/mcp", headers={"X-Probe": "agent"}
        )
        deadline = time.monotonic() + 30
        while True:
            try:
                async with Client(transport) as client:
                    return await client.call_tool(
                        "docs_search", ARGUMENTS, meta=META, raise_on_error=False
                    )
            except Exception:
                if time.monotonic() > deadline or process.poll() is not None:
                    raise
                await asyncio.sleep(0.2)

    try:
        result = asyncio.run(run())
    finally:
        process.terminate()
        process.wait(timeout=15)
        log.close()

    assert not result.is_error
    headers = docs.calls[0]["headers"]
    assert headers["authorization"] == f"Bearer {DOCS_KEY}"
    assert "x-probe" not in headers
    assert (
        f"INFO:reststroke.gate.__main__:gate starting on http://127.0.0.1:{port}/mcp"
        in (tmp_path / "gate.log").read_text()
    )


@pytest.mark.django_db(transaction=True)
def test_a_real_reststroke_stores_the_call_with_its_origin(live_server, docs, web):
    make_agent()
    get_user_model().objects.create_user("requester")
    Tool.objects.create(server="docs", name="search", arguments=OPEN)
    arguments = {"query": "été", "ratio": 1.5, "filters": {"after": None}}
    config = make_config(live_server.url + "/reststroke/", docs, web)

    result = call_gate(config, arguments=arguments)

    call = Call.objects.get()
    assert agent_text(result)["answer"] == "pending"
    assert call.origin_reference == "origin-7f3a"
    assert call.requester.get_username() == "requester"
    assert call.session.reference == "session-7f3a"
    assert call.server_name == "docs"
    assert call.tool_name == "search"
    assert call.arguments == arguments
    assert tool_calls(docs, web) == []


class Session:
    """One gate that lives through several calls, as a real gate does."""

    def __init__(self, config):
        self.gate = build_gate(config)

    def call(self, tool, arguments, meta=None):
        async def run():
            async with Client(self.gate) as client:
                return await client.call_tool(
                    tool, arguments, meta=meta, raise_on_error=False
                )

        return asyncio.run(run())

    def arrive(self, arguments=ARGUMENTS, tool="docs_search"):
        return self.call(tool, arguments, META)

    def come_back(self, handle, meta=KEY_META):
        return self.call("reststroke-answer", {"handle": handle}, meta)

    def cancelled_come_back(self, handle, wait=0.3):
        """Come back, then stop waiting after ``wait`` seconds: the client cancels."""

        async def run():
            async with Client(self.gate) as client:
                with pytest.raises(McpError):
                    await client.call_tool(
                        "reststroke-answer",
                        {"handle": handle},
                        meta=KEY_META,
                        timeout=wait,
                    )

        asyncio.run(run())


def pending_handle(result):
    body = agent_text(result)
    assert body["answer"] == "pending"
    assert body["next"]
    return body["handle"]


def test_after_an_acceptance_the_come_back_forwards_the_exact_call(stub, docs, web):
    arguments = {"query": "éè中", "limit": 10, "ratio": 1.5, "filters": {"a": None}}
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))

    handle = pending_handle(session.arrive(arguments))
    assert tool_calls(docs, web) == []
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    result = session.come_back(handle)

    assert not result.is_error
    assert texts(result) == ["found éè中 on docs"]
    assert [call["arguments"] for call in docs.calls] == [arguments]
    assert docs.calls[0]["tool"] == "search"
    assert docs.calls[0]["headers"]["authorization"] == f"Bearer {DOCS_KEY}"
    assert web.calls == []


def test_after_a_refusal_the_come_back_gives_the_reason(stub, docs, web):
    reason = "reason-7f3a"
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))

    handle = pending_handle(session.arrive())
    stub.set_route(
        "GET", "/calls/42/", 200, {"call": "42", "answer": "no", "reason": reason}
    )
    result = session.come_back(handle)

    assert agent_text(result) == {"answer": "no", "reason": reason}
    assert tool_calls(docs, web) == []


def test_a_come_back_while_pending_keeps_the_handle(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("GET", "/calls/42/", 200, PENDING)
    session = Session(make_config(stub.url, docs, web))

    handle = pending_handle(session.arrive())
    assert pending_handle(session.come_back(handle)) == handle
    again = session.come_back(handle)
    assert pending_handle(again) == handle
    assert agent_text(again)["deadline"] == DEADLINE

    gets = [request for request in stub.requests if request["method"] == "GET"]
    assert len(gets) == 2
    assert tool_calls(docs, web) == []
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    result = session.come_back(handle)
    assert not result.is_error
    assert len(docs.calls) == 1


def test_a_handle_works_once(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))

    handle = pending_handle(session.arrive())
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    stub.set_route(
        "GET", "/calls/42/", 200, {"call": "42", "answer": "yes", "reason": "r"}
    )
    session.come_back(handle)
    again = session.come_back(handle)

    assert agent_text(again) == {"answer": "no", "error": "unknown_handle"}
    assert len(docs.calls) == 1
    assert len([r for r in stub.requests if r["method"] == "GET"]) == 1


OTHER_KEY_META = {META_PREFIX + "agent_key": "other-agent-key-7f3a"}


@pytest.mark.parametrize(
    ("meta", "refusal"),
    [
        (OTHER_KEY_META, {"answer": "no", "error": "unknown_handle"}),
        (
            {},
            {"answer": "no", "error": "missing_field", "field": "agent_key"},
        ),
        (
            {META_PREFIX + "agent_key": "key-\ud800"},
            {"answer": "no", "error": "unknown_handle"},
        ),
    ],
    ids=["other_agent", "no_key", "lone_surrogate"],
)
def test_an_agent_that_did_not_send_the_call_cannot_come_back_for_it(
    stub, docs, web, meta, refusal
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)

    refused = session.come_back(handle, meta)

    assert agent_text(refused) == refusal
    assert len(stub.requests) == 1
    assert tool_calls(docs, web) == []
    assert not session.come_back(handle).is_error
    assert len(docs.calls) == 1


def test_an_unknown_handle_is_refused(stub, docs, web):
    session = Session(make_config(stub.url, docs, web))

    result = session.come_back("not-a-handle")

    assert agent_text(result) == {"answer": "no", "error": "unknown_handle"}
    assert stub.requests == []


def test_a_come_back_after_the_deadline_says_the_call_expired(
    stub, docs, web, monkeypatch
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("POST", "/calls/42/forward/", 200, PENDING)
    stub.set_route("GET", "/calls/42/", 200, YES)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())
    asked = len(stub.requests)

    monkeypatch.setattr(pending, "now", lambda: AT_DEADLINE)
    result = session.come_back(handle)

    assert agent_text(result) == EXPIRED
    assert len(stub.requests) == asked
    assert tool_calls(docs, web) == []


def test_a_pending_answer_past_its_deadline_gives_no_handle(
    stub, docs, web, monkeypatch
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("POST", "/calls/42/forward/", 200, PENDING)
    monkeypatch.setattr(pending, "now", lambda: AT_DEADLINE)

    result = call_gate(make_config(stub.url, docs, web))

    assert agent_text(result) == EXPIRED
    assert tool_calls(docs, web) == []


@pytest.mark.parametrize("later", ["yes", "pending"])
def test_a_deadline_that_passes_during_the_come_back_stops_the_call(
    stub, docs, web, monkeypatch, later
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("GET", "/calls/42/", 200, YES if later == "yes" else PENDING)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())

    def pass_the_deadline(method, path):
        if method == "GET":
            monkeypatch.setattr(pending, "now", lambda: AT_DEADLINE)

    stub.on_request = pass_the_deadline
    result = session.come_back(handle)

    assert agent_text(result) == EXPIRED
    assert forwards_to(stub) == []
    assert tool_calls(docs, web) == []
    assert agent_text(session.come_back(handle)) == EXPIRED
    assert len([r for r in stub.requests if r["method"] == "GET"]) == 1


def test_a_handle_past_its_deadline_leaves_the_memory(monkeypatch):
    store = PendingStore()
    sooner = datetime(2099, 1, 1, tzinfo=UTC)
    first = store.keep(KeptCall("docs", "search", {}, "41", sooner, ""))
    monkeypatch.setattr(pending, "now", lambda: sooner)

    second = store.keep(KeptCall("docs", "search", {}, "42", AT_DEADLINE, ""))

    assert list(store._kept) == [second]
    assert store.take(first, "") is None
    assert pending.handle_expired(first)
    assert not pending.handle_expired(second)


def test_the_come_back_tool_states_how_long_a_handle_lives(stub, docs, web):
    config = make_config(stub.url, docs, web)

    async def run():
        async with Client(build_gate(config)) as client:
            return await client.list_tools()

    (tool,) = [tool for tool in asyncio.run(run()) if tool.name == "reststroke-answer"]

    assert "A handle lives until the deadline of its call" in tool.description
    assert "call_expired" in tool.description
    assert "after a failure of reststroke" in tool.description
    assert (
        "cancel this call before the gate starts to send the call" in tool.description
    )


COME_BACK_FAILURES = {
    "500": (500, b"<html>boom</html>", 0),
    "late": (200, YES, 2),
}


def assert_still_pending(result, handle):
    body = agent_text(result)
    assert body["answer"] == "pending"
    assert body["handle"] == handle
    assert body["deadline"] == DEADLINE


def test_a_come_back_with_reststroke_stopped_or_late_keeps_the_handle(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web, time_limit=0.5))

    handle = pending_handle(session.arrive())
    status, body, delay = COME_BACK_FAILURES["late"]
    stub.set_route("GET", "/calls/42/", status, body, delay=delay)
    started = time.monotonic()
    result = session.come_back(handle)

    assert time.monotonic() - started < 1.5
    assert_still_pending(result, handle)
    assert_still_pending(session.come_back(handle), handle)
    assert tool_calls(docs, web) == []


def test_the_come_back_after_a_failure_of_reststroke_gets_the_answer(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web, time_limit=0.5))
    handle = pending_handle(session.arrive())
    status, body, delay = COME_BACK_FAILURES["500"]
    stub.set_route("GET", "/calls/42/", status, body, delay=delay)
    assert_still_pending(session.come_back(handle), handle)

    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    again = session.come_back(handle)

    assert not again.is_error
    assert len(tool_calls(docs, web)) == 1
    assert agent_text(session.come_back(handle)) == {
        "answer": "no",
        "error": "unknown_handle",
    }


@pytest.mark.parametrize("failing", ["answer", "forward"])
def test_a_failure_of_reststroke_at_the_deadline_keeps_no_handle(
    stub, docs, web, monkeypatch, failing
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())
    stub.set_route("GET", "/calls/42/", 500 if failing == "answer" else 200, YES)

    failing_method = "GET" if failing == "answer" else "POST"

    def pass_the_deadline(method, path):
        if method == failing_method:
            monkeypatch.setattr(pending, "now", lambda: AT_DEADLINE)

    stub.on_request = pass_the_deadline
    result = session.come_back(handle)

    assert agent_text(result) == EXPIRED
    assert agent_text(session.come_back(handle)) == EXPIRED
    assert tool_calls(docs, web) == []


FORWARD_FAILED = {"answer": "no", "error": "forward_failed"}


def assert_no_tool_secret(result, docs):
    shown = json.dumps(texts(result))
    assert DOCS_KEY not in shown
    assert docs.url not in shown
    assert f":{docs.url.split(':')[-1].split('/')[0]}" not in shown


def test_a_tool_error_after_a_come_back_reaches_the_agent(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))

    handle = pending_handle(session.arrive({}, tool="docs_fail"))
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    result = session.come_back(handle)

    assert result.is_error
    assert texts(result) == ["tool-error-7f3a"]
    assert len(docs.calls) == 1


def test_a_tool_error_at_arrival_reaches_the_agent(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)

    result = call_gate(make_config(stub.url, docs, web), "docs_fail", {})

    assert result.is_error
    assert "tool-error-7f3a" in texts(result)[0]


def test_a_stopped_tool_after_a_come_back_gives_a_fixed_refusal(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))

    handle = pending_handle(session.arrive())
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    docs.stop()
    result = session.come_back(handle)

    assert agent_text(result) == FORWARD_FAILED
    assert_no_tool_secret(result, docs)
    assert reports_to(stub) == []
    again = session.come_back(handle)
    assert agent_text(again) == {"answer": "no", "error": "unknown_handle"}


def test_a_stopped_tool_at_arrival_gives_a_fixed_refusal(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    stub.on_request = lambda method, path: docs.stop()

    result = call_gate(make_config(stub.url, docs, web))

    assert agent_text(result) == FORWARD_FAILED
    assert_no_tool_secret(result, docs)
    assert reports_to(stub) == []


def test_two_come_backs_at_once_forward_once(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())
    stub.set_route("GET", "/calls/42/", 200, YES, delay=0.3)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)

    async def run():
        async with Client(session.gate) as client:
            return await asyncio.gather(
                *[
                    client.call_tool(
                        "reststroke-answer",
                        {"handle": handle},
                        meta=KEY_META,
                        raise_on_error=False,
                    )
                    for _ in range(2)
                ]
            )

    results = asyncio.run(run())

    assert sorted(result.is_error for result in results) == [False, True]
    done = next(result for result in results if not result.is_error)
    held = next(result for result in results if result.is_error)
    assert texts(done) == ["found été on docs"]
    assert_still_pending(held, handle)
    assert len(docs.calls) == 1


@pytest.mark.parametrize(
    ("meta", "second"),
    [(KEY_META, "pending"), (OTHER_KEY_META, "unknown_handle")],
    ids=["same_key", "other_key"],
)
def test_a_come_back_while_the_handle_is_held_leaves_it_to_the_first(
    stub, docs, web, meta, second
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())
    stub.set_route("GET", "/calls/42/", 200, PENDING)
    reached, release = threading.Event(), threading.Event()

    def hold(method, path):
        reached.set()
        release.wait(30)

    stub.on_request = hold

    async def run():
        async with Client(session.gate) as client:
            first = asyncio.ensure_future(
                client.call_tool(
                    "reststroke-answer",
                    {"handle": handle},
                    meta=KEY_META,
                    raise_on_error=False,
                )
            )
            try:
                await asyncio.to_thread(reached.wait, 30)
                held = await client.call_tool(
                    "reststroke-answer",
                    {"handle": handle},
                    meta=meta,
                    raise_on_error=False,
                )
            finally:
                release.set()
            return held, await first

    held, first = asyncio.run(run())

    assert len([r for r in stub.requests if r["method"] == "GET"]) == 1
    assert_still_pending(first, handle)
    if second == "pending":
        assert_still_pending(held, handle)
    else:
        assert agent_text(held) == {"answer": "no", "error": "unknown_handle"}
    stub.on_request = None
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)

    assert not session.come_back(handle).is_error
    assert len(tool_calls(docs, web)) == 1


def served_definition(server, name):
    """Return the definition of the tool ``name`` that ``server`` serves, as stored."""

    async def run():
        async with Client(server.url) as client:
            return await client.list_tools()

    (tool,) = [tool for tool in asyncio.run(run()) if tool.name == name]
    return tool.model_dump(
        mode="json", by_alias=True, exclude_none=True, exclude={"name"}
    )


@pytest.mark.django_db(transaction=True)
def test_a_real_reststroke_accept_rule_reaches_the_tool_once(live_server, docs, web):
    make_agent()
    tool = reviewed_tool(
        server="docs",
        name="search",
        sends_data_out=False,
        arguments=OPEN,
        definition=served_definition(docs, "search"),
    )
    make_requester(tool)
    Rule.objects.create(tool=tool, effect=Rule.Effect.ACCEPT)
    config = make_config(live_server.url + "/reststroke/", docs, web)

    result = call_gate(config)

    assert not result.is_error
    assert len(docs.calls) == 1
    assert web.calls == []
    assert Call.objects.get().outcome == Call.Outcome.SUCCEEDED


@pytest.mark.django_db(transaction=True)
def test_a_real_reststroke_refuse_rule_gives_its_reason(live_server, docs, web):
    make_agent()
    get_user_model().objects.create_user("requester")
    tool = Tool.objects.create(server="docs", name="search", arguments=OPEN)
    Rule.objects.create(tool=tool, effect=Rule.Effect.REFUSE)
    config = make_config(live_server.url + "/reststroke/", docs, web)

    result = call_gate(config)

    assert agent_text(result) == {"answer": "no", "reason": "refused_by_rule"}
    assert tool_calls(docs, web) == []


def forwards_to(stub):
    return [r for r in stub.requests if r["path"].endswith("/forward/")]


def reports_to(stub):
    return [r for r in stub.requests if r["path"].endswith("/outcome/")]


def test_yes_at_arrival_asks_the_forward_before_the_tool(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    order = []
    stub.on_request = lambda method, path: order.append((method, path, len(docs.calls)))

    result = call_gate(make_config(stub.url, docs, web))

    assert not result.is_error
    assert order == [
        ("POST", "/reststroke/calls/", 0),
        ("POST", "/reststroke/calls/42/forward/", 0),
        ("POST", "/reststroke/calls/42/outcome/", 1),
    ]
    assert len(docs.calls) == 1
    (forward,) = forwards_to(stub)
    assert forward["headers"]["content-type"] == "application/json"
    assert forward["body"] == {}


@pytest.mark.parametrize("moment", ["arrival", "come_back"])
@pytest.mark.parametrize(
    ("tool", "outcome"), [("docs_search", "succeeded"), ("docs_fail", "failed")]
)
def test_the_gate_reports_the_outcome_when_the_tool_answers(
    stub, docs, web, moment, tool, outcome
):
    stub.set_route("POST", "/calls/", 201, YES if moment == "arrival" else PENDING)
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    stub.set_route(
        "POST", "/calls/42/outcome/", 200, {"call": "42", "outcome": outcome}
    )
    session = Session(make_config(stub.url, docs, web))

    result = session.arrive({} if tool == "docs_fail" else ARGUMENTS, tool=tool)
    if moment == "come_back":
        result = session.come_back(pending_handle(result))

    assert result.is_error == (outcome == "failed")
    assert len(docs.calls) == 1
    (report,) = reports_to(stub)
    assert report["method"] == "POST"
    assert report["path"] == "/reststroke/calls/42/outcome/"
    assert report["headers"]["content-type"] == "application/json"
    assert report["body"] == {"outcome": outcome}


@pytest.mark.parametrize("case", ["refused", "late"])
def test_a_failed_report_leaves_the_result_of_the_tool(stub, docs, web, case, caplog):
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    if case == "refused":
        stub.set_route("POST", "/calls/42/outcome/", 409, {"error": "outcome_not_open"})
    else:
        stub.set_route("POST", "/calls/42/outcome/", 200, {}, delay=2)
    config = make_config(stub.url, docs, web, time_limit=0.5)

    started = time.monotonic()
    result = call_gate(config)

    assert time.monotonic() - started < 2
    assert not result.is_error
    assert texts(result) == ["found été on docs"]
    assert len(reports_to(stub)) == 1
    assert "reststroke did not store the outcome" in caplog.text


def test_pending_on_forward_keeps_a_handle(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, PENDING)
    session = Session(make_config(stub.url, docs, web))

    handle = pending_handle(session.arrive())

    assert tool_calls(docs, web) == []
    stub.set_route("GET", "/calls/42/", 200, PENDING)
    assert pending_handle(session.come_back(handle)) == handle
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    assert not session.come_back(handle).is_error
    assert len(docs.calls) == 1


def test_pending_on_forward_at_come_back_puts_the_handle_back(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, PENDING)
    session = Session(make_config(stub.url, docs, web))

    handle = pending_handle(session.arrive())
    assert pending_handle(session.come_back(handle)) == handle

    assert tool_calls(docs, web) == []
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    assert not session.come_back(handle).is_error
    assert len(docs.calls) == 1


@pytest.mark.parametrize("moment", ["arrival", "come_back"])
def test_no_on_forward_gives_the_reason(stub, docs, web, moment):
    refusal = {"call": "42", "answer": "no", "reason": "reason-7f3a"}
    stub.set_route("POST", "/calls/", 201, YES if moment == "arrival" else PENDING)
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, refusal)
    session = Session(make_config(stub.url, docs, web))

    result = session.arrive()
    if moment == "come_back":
        result = session.come_back(pending_handle(result))

    assert agent_text(result) == {"answer": "no", "reason": "reason-7f3a"}
    assert tool_calls(docs, web) == []


def test_a_failed_forward_request_at_the_arrival_is_no_answer(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, YES)

    result = call_gate(make_config(stub.url, docs, web))

    assert agent_text(result) == REFUSAL
    assert tool_calls(docs, web) == []


def test_a_failed_forward_request_at_the_come_back_keeps_the_handle(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("GET", "/calls/42/", 200, YES)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())

    assert_still_pending(session.come_back(handle), handle)
    assert tool_calls(docs, web) == []
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    again = session.come_back(handle)

    assert not again.is_error
    assert len(tool_calls(docs, web)) == 1
    assert len(forwards_to(stub)) == 2


def cancelled_at(stub, session, handle, method, path, answer):
    """Make a come back that the agent cancels while reststroke has not answered."""
    stub.set_route(method, path, 200, answer, delay=1.5)
    session.cancelled_come_back(handle)
    stub.set_route(method, path, 200, answer)


def test_a_come_back_cancelled_while_waiting_for_the_answer_keeps_the_handle(
    stub, docs, web
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())

    cancelled_at(stub, session, handle, "GET", "/calls/42/", PENDING)
    assert_still_pending(session.come_back(handle), handle)
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    result = session.come_back(handle)

    assert not result.is_error
    assert len(tool_calls(docs, web)) == 1
    assert len(forwards_to(stub)) == 1


@pytest.mark.parametrize("recorded", [False, True])
def test_a_come_back_cancelled_during_the_forward_request_keeps_the_handle(
    stub, docs, web, recorded
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("GET", "/calls/42/", 200, YES)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())

    after = {"call": "42", "answer": "no", "reason": ""} if recorded else YES
    cancelled_at(stub, session, handle, "POST", "/calls/42/forward/", after)
    result = session.come_back(handle)

    assert len(forwards_to(stub)) == 2
    if recorded:
        assert agent_text(result) == {"answer": "no", "reason": ""}
        assert tool_calls(docs, web) == []
    else:
        assert not result.is_error
        assert len(tool_calls(docs, web)) == 1


def test_a_come_back_cancelled_while_the_tool_runs_keeps_no_handle(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive(tool="docs_slow", arguments={}))

    session.cancelled_come_back(handle, wait=1.0)

    assert [call["tool"] for call in docs.calls] == ["slow"]
    assert len(forwards_to(stub)) == 1
    assert agent_text(session.come_back(handle)) == {
        "answer": "no",
        "error": "unknown_handle",
    }
    assert len(forwards_to(stub)) == 1
    assert len(docs.calls) == 1


def test_a_come_back_cancelled_at_the_deadline_keeps_no_handle(
    stub, docs, web, monkeypatch
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())
    stub.set_route("GET", "/calls/42/", 200, PENDING, delay=1.5)
    stub.on_request = lambda method, path: monkeypatch.setattr(
        pending, "now", lambda: AT_DEADLINE
    )

    session.cancelled_come_back(handle)
    asked = len(stub.requests)

    assert agent_text(session.come_back(handle)) == EXPIRED
    assert len(stub.requests) == asked
    assert tool_calls(docs, web) == []


def test_a_come_back_after_a_recorded_forward_with_no_reply_gets_no(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("GET", "/calls/42/", 200, YES)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())
    assert_still_pending(session.come_back(handle), handle)

    stub.set_route(
        "POST", "/calls/42/forward/", 200, {"call": "42", "answer": "no", "reason": ""}
    )
    again = session.come_back(handle)

    assert agent_text(again) == {"answer": "no", "reason": ""}
    assert tool_calls(docs, web) == []


def real_setup():
    make_agent()
    get_user_model().objects.create_user("requester")
    tool = Tool.objects.create(server="docs", name="search", arguments=OPEN)
    group = Group.objects.create(name="deciders")
    DecisionRight.objects.create(tool=tool, group=group)
    decider = get_user_model().objects.create_user("decider")
    decider.groups.add(group)
    return decider


@pytest.mark.django_db(transaction=True)
def test_a_real_reststroke_forwards_an_accepted_call_once(live_server, docs, web):
    decider = real_setup()
    session = Session(make_config(live_server.url + "/reststroke/", docs, web))

    handle = pending_handle(session.arrive())
    call = Call.objects.get()
    decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)
    result = session.come_back(handle)

    assert not result.is_error
    assert texts(result) == ["found été on docs"]
    assert len(docs.calls) == 1
    call.refresh_from_db()
    assert call.status == CallStatus.FORWARDED
    assert call.outcome == Call.Outcome.SUCCEEDED
    direct = gate_client().post(
        reverse("reststroke:forward", args=[call.pk]),
        {},
        content_type="application/json",
    )
    assert direct.json() == {"call": str(call.pk), "answer": "no", "reason": ""}
    read = gate_client().get(reverse("reststroke:answer", args=[call.pk]))
    assert read.json() == {"call": str(call.pk), "answer": "no", "reason": ""}
    assert agent_text(session.come_back(handle)) == {
        "answer": "no",
        "error": "unknown_handle",
    }
    assert len(docs.calls) == 1


@pytest.mark.django_db(transaction=True)
def test_a_call_changed_after_acceptance_is_not_forwarded_by_a_real_gate(
    live_server, docs, web
):
    decider = real_setup()
    session = Session(make_config(live_server.url + "/reststroke/", docs, web))

    handle = pending_handle(session.arrive())
    call = Call.objects.get()
    decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)
    Call.objects.filter(pk=call.pk).update(arguments={"query": "changed-7f3a"})
    result = session.come_back(handle)

    assert pending_handle(result) == handle
    assert tool_calls(docs, web) == []
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    entry = AuditEntry.objects.filter(call=call).last()
    assert entry.reason_code == FINGERPRINT_MISMATCH
    assert entry.new_status == CallStatus.PENDING


def offer_more_than_tools(mcp):
    @mcp.resource("memo://one")
    def memo() -> str:
        return "resource-text-7f3a"

    @mcp.resource("record://{identifier}")
    def record(identifier: str) -> str:
        return f"record-text-7f3a {identifier}"

    @mcp.prompt
    def greet(name: str) -> str:
        return "prompt-text-7f3a"


@pytest.fixture
def rich_docs():
    with FakeToolServer("docs", DOCS_KEY, setup=offer_more_than_tools) as server:
        yield server


REFUSED_REQUESTS = {
    "resources/list": lambda client: client.list_resources(),
    "resources/templates/list": lambda client: client.list_resource_templates(),
    "resources/read": lambda client: client.read_resource("memo://docs/one"),
    "resources/read on a template": lambda client: client.read_resource(
        "record://docs/42"
    ),
    "prompts/list": lambda client: client.list_prompts(),
    "prompts/get": lambda client: client.get_prompt("docs_greet", {"name": "x"}),
    "completion/complete": lambda client: client.complete(
        {"type": "ref/prompt", "name": "docs_greet"}, {"name": "name", "value": "x"}
    ),
}


@pytest.mark.parametrize("case", REFUSED_REQUESTS)
def test_a_request_other_than_the_list_and_the_calls_is_refused(
    stub, rich_docs, web, case
):
    config = make_config(stub.url, rich_docs, web)

    async def run():
        async with Client(build_gate(config)) as client:
            return await REFUSED_REQUESTS[case](client)

    with pytest.raises(McpError, match=re.escape(REQUEST_REFUSED_TEXT)):
        asyncio.run(run())

    assert not {
        "resources/list",
        "resources/templates/list",
        "resources/read",
        "prompts/list",
        "prompts/get",
        "completion/complete",
    } & set(rich_docs.methods)
    assert stub.requests == []


def test_a_session_of_protocol_2025_11_25_starts_pings_and_lists_the_tools(
    stub, docs, web
):
    config = make_config(stub.url, docs, web)

    async def run():
        async with Client(build_gate(config), mode="legacy") as client:
            return (
                client.protocol_version,
                await client.ping(),
                await client.list_tools(),
            )

    version, pinged, tools = asyncio.run(run())

    assert version == "2025-11-25"
    assert pinged is True
    assert {"docs_search", "docs_fail", "web_search"} <= {tool.name for tool in tools}


def test_the_agent_sees_only_the_served_tools_that_reststroke_stored(stub, docs, web):
    stored = {"web"}
    stub.set_route(
        "POST", "/tools/", lambda body: 200 if body["server"] in stored else 400, {}
    )
    config = make_config(stub.url, docs, web)

    async def run():
        async with Client(build_gate(config)) as client:
            listed = await client.list_tools()
        async with Client(docs.url) as client:
            served = await client.list_tools()
        return listed, served

    listed, served = asyncio.run(run())

    assert {tool.name.partition("_")[0] for tool in listed} == stored | {
        "reststroke-answer"
    }
    reports = {report["body"]["server"]: report["body"] for report in stub.reports}
    assert set(reports) == {"docs", "web"}
    assert reports["docs"]["tools"] == [
        tool.model_dump(mode="json", by_alias=True, exclude_none=True)
        for tool in served
    ]


NOTICE_PATH = "/reststroke/tools/refused/"
ARRIVAL_PATH = "/reststroke/calls/"


def notices_to(stub):
    return [r for r in stub.requests if r["path"] == NOTICE_PATH]


def arrivals_to(stub):
    return [r for r in stub.requests if r["path"] == ARRIVAL_PATH]


def test_the_first_call_after_a_start_reports_before_its_arrival(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    seen = []
    stub.on_request = lambda method, path: seen.append((path, len(stub.reports)))
    config = make_config(stub.url, docs, web)

    async def two_calls():
        async with Client(build_gate(config)) as client:
            started = len(stub.reports)
            await client.call_tool("docs_search", ARGUMENTS, meta=META)
            between = len(stub.reports)
            await client.call_tool("docs_search", ARGUMENTS, meta=META)
            return started, between

    # The second gate is the same gate after a stop or a crash.
    for _ in range(2):
        seen.clear()
        started, between = asyncio.run(two_calls())
        assert [n for path, n in seen if path == ARRIVAL_PATH] == [started + 1, between]
        assert stub.reports[started]["body"]["server"] == "docs"
    assert len(docs.calls) == 4


# The answer of reststroke to the report of the tools of docs, and the code of
# the notice; None for an unknown outcome, which sends no notice.
REPORT_ENDS = {
    "400-code": (400, {"error": "invalid_field"}, 0, "invalid_field"),
    "400-no-json": (400, b"<h1>Bad Request (400)</h1>", 0, "status_400"),
    "400-code-outside-pattern": (400, {"error": "bad code"}, 0, "status_400"),
    "400-json-too-deep": (400, b"[" * 100_000, 0, "status_400"),
    "413": (413, b"", 0, "status_413"),
    "415": (415, {"error": "unsupported_media_type"}, 0, "unsupported_media_type"),
    "500": (500, b"", 0, None),
    "404": (404, b"", 0, None),
    "time-limit": (200, {}, 1, None),
    "closed-port": (None, None, 0, None),
}


@pytest.mark.parametrize("case", REPORT_ENDS)
def test_a_report_not_stored_refuses_the_call_and_a_refusal_sends_a_notice(
    stub, docs, web, case
):
    status, body, delay, code = REPORT_ENDS[case]
    only_docs = lambda sent: status if sent["server"] == "docs" else 200
    stub.set_route("POST", "/tools/", only_docs, body, delay=delay)
    stub.set_route("POST", "/tools/refused/", 200, {})
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    url = stub.url if status else f"http://127.0.0.1:{closed_port()}/reststroke/"
    config = make_config(url, docs, web, time_limit=0.5)

    async def run():
        async with Client(build_gate(config)) as client:
            called = await client.call_tool(
                "docs_search", ARGUMENTS, meta=META, raise_on_error=False
            )
            return called, await client.list_tools()

    called, listed = asyncio.run(run())

    assert agent_text(called) == REFUSAL
    assert not [tool for tool in listed if tool.name.startswith("docs_")]
    assert tool_calls(docs, web) == []
    refused = [r for r in stub.reports if r["body"]["server"] == "docs"] if code else []
    notice = {"server": "docs", "code": code}
    assert [(r["path"], r["body"]) for r in stub.requests] == [
        (NOTICE_PATH, notice)
    ] * len(refused)
    assert all(
        r["headers"]["authorization"] == f"Bearer {GATE_KEY}" for r in stub.requests
    )


@pytest.mark.parametrize("status", [400, 500], ids=["refused", "unknown"])
def test_after_a_report_not_stored_a_stored_report_lets_the_call_go(
    stub, docs, web, status
):
    stub.set_route("POST", "/tools/", status, {})
    stub.set_route("POST", "/tools/refused/", 200, {})
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    session = Session(make_config(stub.url, docs, web))

    assert agent_text(session.arrive()) == REFUSAL
    stub.set_route("POST", "/tools/", 200, {})

    assert texts(session.arrive()) == ["found été on docs"]
    assert len(arrivals_to(stub)) == 1


def test_a_failed_list_of_the_tool_server_leaves_the_server_closed(stub, docs, web):
    stub.set_route("POST", "/tools/", 500, {})
    stub.set_route("POST", "/calls/", 201, YES)
    session = Session(make_config(stub.url, docs, web))
    session.arrive()
    # The proxy still finds the tool in its cache, so the call reaches the gate.
    docs.stop()
    stub.set_route("POST", "/tools/", 200, {})

    assert agent_text(session.arrive()) == REFUSAL
    assert len(stub.reports) == 1
    assert arrivals_to(stub) == []


def test_a_call_cancelled_while_the_report_waits_leaves_the_server_closed(
    stub, docs, web
):
    reached = threading.Event()
    stub.set_route("POST", "/tools/", lambda sent: reached.set() or 200, {}, delay=2)
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    session = Session(make_config(stub.url, docs, web))

    async def cancelled():
        async with Client(session.gate) as client:
            with pytest.raises(McpError):
                await client.call_tool("docs_search", ARGUMENTS, meta=META, timeout=1)

    asyncio.run(cancelled())
    assert reached.is_set()
    stub.set_route("POST", "/tools/", 200, {})
    seen = []
    stub.on_request = lambda method, path: seen.append((path, len(stub.reports)))

    assert texts(session.arrive()) == ["found été on docs"]
    assert seen[0] == (ARRIVAL_PATH, 2)


NOTICE_FAILURES = {"500": (500, b"", 0), "time-limit": (200, {}, 1)}


@pytest.mark.parametrize("failure", NOTICE_FAILURES)
def test_a_failed_notice_is_logged_and_the_next_call_sends_it_again(
    stub, docs, web, failure, caplog
):
    stub.set_route("POST", "/tools/", 400, {"error": "invalid_field"})
    stub.set_route("POST", "/tools/refused/", *NOTICE_FAILURES[failure])
    session = Session(make_config(stub.url, docs, web, time_limit=0.5))

    first = session.arrive()
    lines = [r for r in caplog.records if "did not take the notice" in r.message]
    second = session.arrive()

    assert agent_text(first) == agent_text(second) == REFUSAL
    assert [(r.levelname, "server=docs" in r.message) for r in lines] == [
        ("WARNING", True)
    ]
    assert len(stub.reports) == len(notices_to(stub)) == 2
    assert arrivals_to(stub) == []


@pytest.mark.django_db(transaction=True)
def test_a_real_reststroke_forgets_the_tools_after_a_report_over_the_body_limit(
    live_server, docs, web, settings, caplog
):
    make_agent()
    tool = reviewed_tool(
        server="docs",
        name="search",
        sends_data_out=False,
        arguments=OPEN,
        definition=served_definition(docs, "search"),
    )
    make_requester(tool)
    Rule.objects.create(tool=tool, effect=Rule.Effect.ACCEPT)
    # Above the size of the notice, below the size of the report of docs.
    settings.DATA_UPLOAD_MAX_MEMORY_SIZE = 1000

    result = call_gate(make_config(live_server.url + "/reststroke/", docs, web))

    assert agent_text(result) == REFUSAL
    assert docs.calls == []
    assert not Call.objects.exists()
    tool.refresh_from_db()
    assert tool.definition == {}
    assert tool.to_review
    assert "server='docs' code=status_400" in caplog.text


async def decline_input(message, response_type, params, context):
    return ElicitResult(action="decline")


AGENTS = {
    "2025-11-25": {"mode": "legacy"},
    "2026-07-28": {"mode": "auto", "elicitation_handler": decline_input},
}


def run_agent(config, agent, steps, **options):
    """Run ``steps`` with a client of the given agent revision on the gate."""

    async def run():
        async with Client(build_gate(config), **AGENTS[agent], **options) as client:
            return await steps(client)

    return asyncio.run(run())


def reach_tool(stub, config, agent, path, tool, arguments, **options):
    """List the tools, then call ``tool`` on the arrival path or the come-back path."""
    stub.set_route("POST", "/calls/", 201, YES if path == "arrival" else PENDING)
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)

    async def steps(client):
        await client.list_tools()
        result = await client.call_tool(
            tool, arguments, meta=META, raise_on_error=False
        )
        if path == "come_back":
            handle = pending_handle(result)
            result = await client.call_tool(
                "reststroke-answer",
                {"handle": handle},
                meta=KEY_META,
                raise_on_error=False,
            )
        return result

    return run_agent(config, agent, steps, **options)


@pytest.mark.parametrize("path", ["arrival", "come_back"])
@pytest.mark.parametrize("agent", AGENTS)
def test_the_tool_server_gets_protocol_2025_11_25_whatever_the_agent(
    stub, docs, web, agent, path
):
    result = reach_tool(
        stub, make_config(stub.url, docs, web), agent, path, "docs_search", ARGUMENTS
    )

    assert texts(result) == ["found été on docs"]
    assert "server/discover" not in docs.methods
    assert {"initialize", "tools/list", "tools/call"} <= set(docs.methods)
    assert set(docs.versions) == {"2025-11-25"}


@pytest.mark.parametrize("tool", ["docs_ask_input", "docs_ask_state"])
@pytest.mark.parametrize("path", ["arrival", "come_back"])
@pytest.mark.parametrize("agent", AGENTS)
def test_an_input_required_result_fails_the_forward_and_the_tool_gets_one_call(
    stub, docs, web, agent, path, tool
):
    result = reach_tool(stub, make_config(stub.url, docs, web), agent, path, tool, {})

    assert agent_text(result) == {"answer": "no", "error": "forward_failed"}
    assert [call["tool"] for call in docs.calls] == [tool.removeprefix("docs_")]
    assert not reports_to(stub)


# Reason: the tool server of this test sends sampling and roots requests on
# purpose, and mcp 2.3.0 marks both as deprecated. With an error, the call
# fails in the tool server before it sends its request, and the test would no
# longer prove that the gate refuses it.
@pytest.mark.filterwarnings(
    "ignore:The (sampling|roots) capability is deprecated:"
    "mcp.shared.exceptions.MCPDeprecationWarning"
)
def test_a_tool_server_gets_no_sampling_elicitation_or_roots(stub, docs, web):
    docs.probe_on_list = True
    handled = []

    async def sample(messages, params, context):
        handled.append("sampling")
        return "text"

    async def elicit(message, response_type, params, context):
        handled.append("elicitation")
        return ElicitResult(action="decline")

    async def roots(context):
        handled.append("roots")
        return []

    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    stub.set_route("POST", "/calls/42/outcome/", 200, {})
    handlers = {
        "mode": "legacy",
        "sampling_handler": sample,
        "elicitation_handler": elicit,
        "roots": roots,
    }
    results = {}

    async def run():
        async with Client(
            build_gate(make_config(stub.url, docs, web)), **handlers
        ) as client:
            await client.list_tools()
            results["arrival"] = await client.call_tool(
                "docs_ask_client", meta=META, raise_on_error=False
            )
            stub.set_route("POST", "/calls/", 201, PENDING)
            kept = await client.call_tool(
                "docs_ask_client", meta=META, raise_on_error=False
            )
            results["come_back"] = await client.call_tool(
                "reststroke-answer",
                {"handle": pending_handle(kept)},
                meta=KEY_META,
                raise_on_error=False,
            )

    asyncio.run(run())

    refused = dict.fromkeys(("sampling", "elicitation", "roots"), "error")
    assert docs.list_probes
    assert all(probe == refused for probe in docs.list_probes)
    for path in ("arrival", "come_back"):
        assert json.loads(texts(results[path])[0]) == refused
    assert handled == []


AGENT_INPUT = {"answer": {"action": "accept", "content": {"answer": "agent-7f3a"}}}


@pytest.mark.parametrize("path", ["arrival", "come_back"])
@pytest.mark.parametrize("agent", AGENTS)
def test_no_input_response_of_the_agent_reaches_the_tool(stub, docs, web, agent, path):
    stub.set_route("POST", "/calls/", 201, YES if path == "arrival" else PENDING)
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)

    async def steps(client):
        result = await client.session.call_tool(
            "docs_read_input", {}, meta=META, input_responses=AGENT_INPUT
        )
        if path == "come_back":
            result = await client.session.call_tool(
                "reststroke-answer",
                {"handle": pending_handle(result)},
                meta=KEY_META,
                input_responses=AGENT_INPUT,
            )
        return result

    result = run_agent(make_config(stub.url, docs, web), agent, steps)

    assert texts(result) == ["null"]
    assert [call["tool"] for call in docs.calls] == ["read_input"]


@pytest.mark.parametrize("agent", AGENTS)
def test_no_notification_of_the_agent_reaches_the_tool_server(stub, docs, web, agent):
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    notifications = [
        RootsListChangedNotification(),
        ProgressNotification(
            params=ProgressNotificationParams(progress_token="t-7f3a", progress=1.0)
        ),
        Notification(method="notifications/made-up-7f3a", params={}),
    ]

    async def steps(client):
        await client.list_tools()
        for notification in notifications:
            await client.session.send_notification(notification)
        await client.call_tool("docs_search", ARGUMENTS, meta=META)

    run_agent(make_config(stub.url, docs, web), agent, steps)

    assert "tools/call" in docs.methods
    assert not [m for m in docs.methods if m.startswith("notifications/made-up")]
    assert not {"notifications/roots/list_changed", "notifications/progress"} & set(
        docs.methods
    )


JSON_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
}
MODERN_META = {
    "io.modelcontextprotocol/clientInfo": {"name": "probe", "version": "1"},
    "io.modelcontextprotocol/clientCapabilities": {},
}


@pytest.fixture
def gate_url(stub, docs, web, tmp_path):
    port = closed_port()
    (tmp_path / "docs_key").write_text(DOCS_KEY + "\n")
    (tmp_path / "web_key").write_text(WEB_KEY + "\n")
    (tmp_path / "gate_key").write_text(GATE_KEY + "\n")
    (tmp_path / "gate.toml").write_text(
        f'reststroke_url = "{stub.url}"\n'
        'reststroke_key_file = "gate_key"\n'
        f"port = {port}\n"
        f'[servers.docs]\nurl = "{docs.url}"\nkey_file = "docs_key"\n'
        f'[servers.web]\nurl = "{web.url}"\nkey_file = "web_key"\n'
    )
    with (tmp_path / "gate.log").open("w") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "reststroke.gate", str(tmp_path / "gate.toml")],
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 30
            while process.poll() is None and time.monotonic() < deadline:
                with socket.socket() as sock:
                    if sock.connect_ex(("127.0.0.1", port)) == 0:
                        break
                time.sleep(0.1)
            yield f"http://127.0.0.1:{port}/mcp"
        finally:
            process.terminate()
            process.wait(timeout=15)


def post(url, message, headers=None):
    """POST a JSON-RPC message; return the status, the headers and the JSON body."""
    request = urllib.request.Request(
        url,
        data=json.dumps(message).encode(),
        headers={**JSON_HEADERS, **(headers or {})},
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        response = opener.open(request, timeout=10)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        text = response.read().decode()
        data = [line[5:] for line in text.splitlines() if line.startswith("data:")]
        return response.status, response.headers, json.loads(data[0] if data else text)


def initialize_message(revision):
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": revision,
            "capabilities": {},
            "clientInfo": {"name": "probe", "version": "1"},
        },
    }


def initialize(url, revision):
    return post(url, initialize_message(revision))


def tools_list(url, headers, params=None):
    message = {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": params}
    return post(url, message, headers)


def tool_names(body):
    return {tool["name"] for tool in body["result"]["tools"]}


def modern_list(url, revision):
    meta = {"io.modelcontextprotocol/protocolVersion": revision, **MODERN_META}
    headers = {"Mcp-Method": "tools/list", "MCP-Protocol-Version": revision}
    return tools_list(url, headers, {"_meta": meta})


@pytest.mark.parametrize(
    "offered",
    ["2024-11-05", "2025-03-26", "2025-06-18", "2099-01-01", SESSION_REVISION],
)
def test_initialize_gets_the_accepted_revision(gate_url, offered):
    status, headers, body = initialize(gate_url, offered)

    assert status == 200
    assert body["result"]["protocolVersion"] == SESSION_REVISION
    session = {"Mcp-Session-Id": headers["Mcp-Session-Id"]}
    _, _, listed = tools_list(gate_url, session)
    assert "docs_search" in tool_names(listed)


def test_a_session_request_with_an_older_revision_header_reaches_no_tool_server(
    gate_url, docs, web
):
    _, headers, _ = initialize(gate_url, SESSION_REVISION)
    session = {"Mcp-Session-Id": headers["Mcp-Session-Id"]}
    seen = len(docs.methods) + len(web.methods)

    status, _, body = tools_list(
        gate_url, {**session, "MCP-Protocol-Version": "2024-11-05"}
    )

    assert status == 400
    assert body["error"]["code"] == -32022
    assert len(docs.methods) + len(web.methods) == seen
    for extra in ({"MCP-Protocol-Version": SESSION_REVISION}, {}):
        status, _, body = tools_list(gate_url, {**session, **extra})
        assert status == 200
        assert "docs_search" in tool_names(body)


def test_a_request_of_2026_07_28_with_an_unknown_revision_gets_the_error(
    gate_url, docs, web
):
    seen = len(docs.methods) + len(web.methods)

    status, _, body = modern_list(gate_url, "2099-01-01")

    assert status == 400
    assert body["error"]["code"] == -32022
    assert body["error"]["data"]["supported"] == [MODERN_REVISION]
    assert len(docs.methods) + len(web.methods) == seen
    status, _, body = modern_list(gate_url, MODERN_REVISION)
    assert status == 200
    assert "docs_search" in tool_names(body)


ANNOUNCED = {"tools": {}}


def discover(url):
    meta = {"io.modelcontextprotocol/protocolVersion": MODERN_REVISION, **MODERN_META}
    headers = {"Mcp-Method": "server/discover", "MCP-Protocol-Version": MODERN_REVISION}
    message = {"jsonrpc": "2.0", "id": 3, "method": "server/discover"}
    return post(url, {**message, "params": {"_meta": meta}}, headers)


def made_up_method(url, revision):
    """Send a request with a made-up method name in the given revision."""
    message = {"jsonrpc": "2.0", "id": 4, "method": "com.example/new"}
    if revision == SESSION_REVISION:
        _, headers, _ = initialize(url, revision)
        return post(
            url,
            {**message, "params": {}},
            {"Mcp-Session-Id": headers["Mcp-Session-Id"]},
        )
    meta = {"io.modelcontextprotocol/protocolVersion": revision, **MODERN_META}
    headers = {"Mcp-Method": "com.example/new", "MCP-Protocol-Version": revision}
    return post(url, {**message, "params": {"_meta": meta}}, headers)


def test_the_gate_announces_only_the_tools_in_2025_11_25(gate_url):
    _, _, body = initialize(gate_url, SESSION_REVISION)

    assert body["result"]["capabilities"] == ANNOUNCED
    assert body["result"]["serverInfo"]["version"] == version("django-reststroke")


def test_the_gate_announces_only_the_tools_in_2026_07_28(gate_url):
    status, _, body = discover(gate_url)

    assert status == 200
    result = body["result"]
    assert result["capabilities"] == ANNOUNCED
    assert result["supportedVersions"] == [MODERN_REVISION]
    server_info = result["_meta"]["io.modelcontextprotocol/serverInfo"]
    assert server_info["version"] == version("django-reststroke")


@pytest.mark.parametrize("revision", [SESSION_REVISION, MODERN_REVISION])
def test_a_made_up_method_is_refused_and_reaches_no_tool_server(
    gate_url, docs, web, revision
):
    _, _, body = made_up_method(gate_url, revision)

    assert body["error"]["code"] == -32601
    assert body["error"]["message"] == REQUEST_REFUSED_TEXT
    assert "com.example/new" not in docs.methods + web.methods


@pytest.mark.parametrize("path", ["arrival", "come_back"])
@pytest.mark.parametrize("agent", AGENTS)
def test_the_gate_passes_no_log_message_and_sets_no_log_level(
    stub, docs, web, agent, path
):
    logs = []

    async def keep(message):
        logs.append(message)

    result = reach_tool(
        stub,
        make_config(stub.url, docs, web),
        agent,
        path,
        "docs_log_message",
        {},
        log_handler=keep,
    )

    assert texts(result) == ["logged"]
    assert logs == []
    assert "logging/setLevel" not in docs.methods


def through_middleware(headers, messages):
    """Run RevisionMiddleware on a POST, with no library behind it.

    Return what the app behind it got (empty if it was not called) and what the
    middleware sent.
    """
    incoming = deque(messages)
    seen = {}
    sent = []

    async def receive():
        return incoming.popleft() if incoming else {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    async def app(scope, receive, send):
        read = len(messages) - len(incoming)
        seen.update(read=read, headers=scope["headers"], messages=[])
        more = True
        while more:
            message = await receive()
            seen["messages"].append(message)
            more = message.get("more_body", False)

    scope = {"type": "http", "method": "POST", "headers": headers}
    asyncio.run(RevisionMiddleware(app)(scope, receive, send))
    return seen, sent


def body_part(body, more=False):
    return {"type": "http.request", "body": body, "more_body": more}


MEBIBYTE = 1024 * 1024


@pytest.mark.parametrize(
    ("headers", "messages", "read"),
    [
        # A declared length over the limit, with one byte sent: nothing read.
        ([(b"content-length", b"50000000")], [body_part(b"{", more=True)], 0),
        # A body in parts with no length: read up to the part that passes it.
        (
            [],
            [body_part(b" " * MEBIBYTE, more=True)] * 6 + [body_part(b"")],
            BODY_LIMIT // MEBIBYTE + 1,
        ),
    ],
    ids=["declared", "in-parts"],
)
def test_a_body_over_the_limit_passes_unchanged(headers, messages, read):
    seen, sent = through_middleware(headers, messages)

    assert seen["read"] == read
    assert seen["headers"] == headers
    assert seen["messages"][: len(messages)] == messages
    assert sent == []


DEEP = (
    b'{"jsonrpc":"2.0","id":1,"method":"initialize","params":'
    + b"[" * 200_000
    + b"]" * 200_000
    + b"}"
)


@pytest.mark.parametrize(
    "body",
    [
        json.dumps(initialize_message([])).encode(),
        DEEP,
    ],
    ids=["list", "deep"],
)
def test_a_body_that_the_gate_cannot_use_passes_unchanged(body):
    seen, _ = through_middleware([], [body_part(body)])

    assert seen["headers"] == []
    assert seen["messages"] == [body_part(body)]


def test_initialize_offers_the_session_revision_with_no_mcp_list():
    # A revision that mcp does not know, and no library behind the middleware.
    body = json.dumps(initialize_message("2099-01-01")).encode()

    seen, _ = through_middleware(
        [(b"content-length", str(len(body)).encode())], [body_part(body)]
    )

    (message,) = seen["messages"]
    assert json.loads(message["body"])["params"]["protocolVersion"] == SESSION_REVISION
    assert seen["headers"] == [(b"content-length", str(len(message["body"])).encode())]


def test_a_revision_header_outside_the_gate_list_reaches_no_app():
    # A revision that mcp does not know, and no library behind the middleware.
    seen, sent = through_middleware(
        [(b"mcp-protocol-version", b"2099-01-01")], [body_part(b"{}")]
    )

    assert seen == {}
    start, body = sent
    assert start["status"] == 400
    assert json.loads(body["body"]) == {
        "jsonrpc": "2.0",
        "id": None,
        "error": {
            "code": -32022,
            "message": "Unsupported protocol version",
            "data": {"supported": [MODERN_REVISION], "requested": "2099-01-01"},
        },
    }


def sent_initialize(revision, name, size=None):
    """Return an initialize body, compact, UTF-8, padded to ``size`` bytes."""
    message = initialize_message(revision)
    message["params"]["clientInfo"]["name"] = name
    body = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode()
    if size is not None:
        message["params"]["clientInfo"]["name"] = name + "a" * (size - len(body))
        body = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode()
    return body


def test_a_rewritten_initialize_keeps_text_outside_ascii_as_long_as_sent():
    # 1 925 000 "é" are 3.85 MB in UTF-8 and 11.55 MB as JSON escapes.
    body = sent_initialize("2025-06-18", "é" * 1_925_000)
    assert len(body) < BODY_LIMIT

    seen, sent = through_middleware(
        [(b"content-length", str(len(body)).encode())], [body_part(body)]
    )

    assert sent == []
    (message,) = seen["messages"]
    assert json.loads(message["body"])["params"]["protocolVersion"] == SESSION_REVISION
    assert len(message["body"]) <= len(body)
    assert seen["headers"] == [(b"content-length", str(len(message["body"])).encode())]


def test_a_rewritten_initialize_over_the_limit_gets_413_and_reaches_no_app():
    body = sent_initialize("a", "", size=BODY_LIMIT - 1)
    assert len(body) < BODY_LIMIT

    seen, sent = through_middleware([], [body_part(body)])

    assert seen == {}
    start, answer = sent
    assert start["status"] == 413
    assert answer["body"] == b"Request body too large"


def test_a_rewritten_initialize_keeps_a_lone_surrogate():
    body = (
        b'{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":'
        b'"2025-06-18","clientInfo":{"name":"\\ud800\\u00e9"}}}'
    )

    seen, sent = through_middleware([], [body_part(body)])

    assert sent == []
    (message,) = seen["messages"]
    params = json.loads(message["body"])["params"]
    assert params["protocolVersion"] == SESSION_REVISION
    assert params["clientInfo"]["name"] == "\ud800é"
