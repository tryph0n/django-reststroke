import asyncio
import json
import subprocess
import sys
import time

import pytest
from agents import make_agent
from declarations import OPEN
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from gate_helpers import (
    ARGUMENTS,
    DEADLINE,
    DOCS_KEY,
    FIELDS,
    KEY_META,
    META,
    PENDING,
    RECORDED,
    REFUSAL,
    WEB_KEY,
    YES,
    Session,
    accepted,
    agent_text,
    call_gate,
    make_config,
    pending_handle,
    texts,
    tool_calls,
)
from gate_keys import GATE_KEY, HANDLE_SECRET_FILE
from gate_servers import closed_port
from tools import person

from reststroke.gate.server import META_PREFIX, PENDING_NEXT, REQUESTER_KEY, build_gate
from reststroke.models import Call, Tool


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
    "403-error": (403, {"error": "unknown_agent"}, 0),
    "422-error": (422, {"error": "invalid_field"}, 0),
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


def test_the_tool_gets_only_the_checked_requester_in_the_meta(stub, docs, web):
    sent = {**YES, "requester": "other-person-7f3a"}
    stub.set_route("POST", "/calls/", 201, sent)
    stub.set_route("POST", "/calls/42/forward/", 200, sent)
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
    assert recorded["meta"][REQUESTER_KEY] == "other-person-7f3a"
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
    stub.set_route("GET", "/calls/42/", 200, accepted("docs_search", arguments))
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
    stub.set_route("GET", "/calls/42/", 200, accepted())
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


@pytest.mark.parametrize("status", [422, 400], ids=["now", "earlier-version"])
def test_an_unknown_requester_looks_like_a_requester_outside_the_list(
    stub, docs, web, status
):
    refused = {"call": "42", "answer": "no", "reason": "not_allowed"}
    stub.set_route("POST", "/calls/", 201, refused)
    outside = agent_text(call_gate(make_config(stub.url, docs, web)))
    stub.set_route("POST", "/calls/", status, {"error": "unknown_requester"})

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
        f'handle_secret_file = "{HANDLE_SECRET_FILE}"\n'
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
            f"http://127.0.0.1:{port}/mcp",
            headers={"X-Probe": "agent"},
            auth=FIELDS["agent_key"],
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
        f"INFO:reststroke.gate.__main__:gate starting on http://127.0.0.1:{port}/mcp in key mode"
        in (tmp_path / "gate.log").read_text()
    )


@pytest.mark.django_db(transaction=True)
def test_a_real_reststroke_stores_the_call_with_its_origin(live_server, docs, web):
    make_agent()
    person("requester")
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
