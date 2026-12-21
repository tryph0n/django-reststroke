import asyncio
import json
import logging

import pytest
from fastmcp import Client
from fastmcp.client.elicitation import ElicitResult
from fastmcp.exceptions import McpError
from fastmcp.server.providers.proxy import ProxyClient
from gate_helpers import (
    AGENTS,
    ARGUMENTS,
    DOCS_KEY,
    FORWARD_FAILED,
    KEY_META,
    META,
    PENDING,
    RECORDED,
    YES,
    accepted,
    agent_text,
    make_config,
    pending_handle,
    reach_tool,
    reports_to,
    run_agent,
    run_http_agent,
    served_gate,
    texts,
)
from gate_servers import LOG_TEXT
from mcp.types import (
    Notification,
    ProgressNotification,
    ProgressNotificationParams,
    RootsListChangedNotification,
)

from reststroke.gate.revisions import MODERN_REVISION
from reststroke.gate.server import REQUESTER_KEY, build_gate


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
    stub, docs, web, link, agent, path, tool
):
    asked = []

    async def record_input_request(message, response_type, params, context):
        asked.append(message)
        return ElicitResult(action="decline")

    result = reach_tool(
        stub,
        make_config(stub.url, docs, web, revision=link),
        agent,
        path,
        tool,
        {},
        elicitation_handler=record_input_request,
    )

    assert agent_text(result) == FORWARD_FAILED
    assert asked == []
    assert [call["tool"] for call in docs.calls] == [tool.removeprefix("docs_")]
    assert not reports_to(stub)


@pytest.mark.parametrize("tool", ["docs_made_up", "docs_no_type"])
@pytest.mark.parametrize("path", ["arrival", "come_back"])
@pytest.mark.parametrize("agent", AGENTS)
def test_a_result_with_a_made_up_or_no_type_fails_the_forward_on_a_2026_07_28_link(
    stub, raw, web, agent, path, tool
):
    result = reach_tool(
        stub,
        make_config(stub.url, raw, web, revision=MODERN_REVISION),
        agent,
        path,
        tool,
        {},
    )

    assert agent_text(result) == FORWARD_FAILED
    assert [call["tool"] for call in raw.calls] == [tool.removeprefix("docs_")]
    assert not reports_to(stub)


@pytest.mark.parametrize("tool", ["docs_drop", "docs_sse_drop"])
@pytest.mark.parametrize("path", ["arrival", "come_back"])
def test_a_connection_that_closes_before_the_answer_fails_the_forward_once(
    stub, raw, web, link, path, tool
):
    result = reach_tool(
        stub,
        make_config(stub.url, raw, web, revision=link),
        "2026-07-28",
        path,
        tool,
        {},
    )

    assert agent_text(result) == FORWARD_FAILED
    assert [call["tool"] for call in raw.calls] == [tool.removeprefix("docs_")]
    assert not reports_to(stub)


@pytest.mark.parametrize("path", ["arrival", "come_back"])
def test_a_call_that_the_agent_cancels_while_the_tool_runs_reaches_it_once(
    stub, docs, web, link, path
):
    stub.set_route("POST", "/calls/", 201, YES if path == "arrival" else PENDING)
    stub.set_route("GET", "/calls/42/", 200, accepted("docs_slow", {}))
    stub.set_route("POST", "/calls/42/forward/", 200, YES)

    async def steps(client):
        await client.list_tools()
        name, arguments, meta = "docs_slow", {}, META
        if path == "come_back":
            kept = await client.call_tool(
                name, arguments, meta=meta, raise_on_error=False
            )
            name, arguments, meta = (
                "reststroke-answer",
                {"handle": pending_handle(kept)},
                KEY_META,
            )
        with pytest.raises(McpError):
            await client.call_tool(name, arguments, meta=meta, timeout=0.5)
        # The tool keeps running: this wait is the proof that the gate sends
        # nothing more and reports nothing while it does.
        await asyncio.sleep(1)

    run_agent(make_config(stub.url, docs, web, revision=link), "2026-07-28", steps)

    assert [call["tool"] for call in docs.calls] == ["slow"]
    assert not reports_to(stub)


@pytest.mark.parametrize("path", ["arrival", "come_back"])
@pytest.mark.parametrize("agent", AGENTS)
def test_a_result_that_breaks_its_output_schema_reaches_the_agent(
    stub, raw, web, link, agent, path
):
    # The agent of this test is a proxy client, which does not check the schema
    # itself, so that only the gate decides.
    result = reach_tool(
        stub,
        make_config(stub.url, raw, web, revision=link),
        agent,
        path,
        "docs_structured",
        {},
        client_class=ProxyClient,
    )

    assert not result.is_error
    assert texts(result) == ["ran structured"]
    assert len(raw.calls) == 1
    assert [report["body"]["outcome"] for report in reports_to(stub)] == ["succeeded"]


@pytest.mark.parametrize("path", ["arrival", "come_back"])
@pytest.mark.parametrize("agent", AGENTS)
@pytest.mark.parametrize(
    ("tool", "arguments", "outcome", "is_error", "shown"),
    [
        ("docs_search", ARGUMENTS, "succeeded", False, "found été on docs"),
        ("docs_fail", {}, "failed", True, "tool-error-7f3a"),
    ],
    ids=["result", "tool-error"],
)
def test_a_result_and_a_tool_error_reach_the_agent_with_one_outcome(
    stub, docs, web, link, agent, path, tool, arguments, outcome, is_error, shown
):
    result = reach_tool(
        stub,
        make_config(stub.url, docs, web, revision=link),
        agent,
        path,
        tool,
        arguments,
    )

    assert result.is_error == is_error
    assert texts(result) == [shown]
    assert [report["body"]["outcome"] for report in reports_to(stub)] == [outcome]
    assert len(docs.calls) == 1


@pytest.mark.parametrize("path", ["arrival", "come_back"])
@pytest.mark.parametrize("agent", AGENTS)
def test_the_progress_of_the_tool_reaches_the_agent(stub, docs, web, link, agent, path):
    seen = []

    async def keep(progress, total, message):
        seen.append((progress, total, message))

    result = reach_tool(
        stub,
        make_config(stub.url, docs, web, revision=link),
        agent,
        path,
        "docs_progress",
        {},
        progress_handler=keep,
    )

    assert texts(result) == ["progressed"]
    assert seen == [(1, 2, "progress-text-7f3a")]


AGENT_META = {
    "com.example/vendor": "vendor-7f3a",
    "io.modelcontextprotocol/logLevel": "critical",
    "traceparent": "00-4bf92f3577b34da6a3c259e1e9bd6e53-00f067aa0c3b2d1c-01",
    "tracestate": "vendor=7f3a",
}
LINK_META_2026_07_28 = {
    "io.modelcontextprotocol/protocolVersion",
    "io.modelcontextprotocol/clientInfo",
    "io.modelcontextprotocol/clientCapabilities",
    "io.modelcontextprotocol/logLevel",
}


@pytest.mark.parametrize("path", ["arrival", "come_back"])
@pytest.mark.parametrize("agent", AGENTS)
def test_the_tool_server_gets_the_requester_and_the_keys_of_the_link_only(
    stub, raw, web, link, agent, path
):
    reach_tool(
        stub,
        make_config(stub.url, raw, web, revision=link),
        agent,
        path,
        "docs_search",
        {},
        agent_meta=AGENT_META,
    )

    (call,) = raw.calls
    meta = dict(call["meta"])
    meta.pop("progressToken", None)
    link_keys = LINK_META_2026_07_28 if link == "2026-07-28" else set()
    assert set(meta) == {REQUESTER_KEY} | link_keys
    assert meta[REQUESTER_KEY] == RECORDED
    if link == "2026-07-28":
        assert meta["io.modelcontextprotocol/clientCapabilities"] == {}
        assert meta["io.modelcontextprotocol/logLevel"] == "debug"
    assert set(call["params"]) == {"name", "arguments", "_meta"}


@pytest.mark.parametrize("path", ["arrival", "come_back"])
@pytest.mark.parametrize("agent", AGENTS)
def test_no_http_header_of_the_agent_reaches_the_tool_server(
    stub, raw, web, link, agent, path
):
    stub.set_route("POST", "/calls/", 201, YES if path == "arrival" else PENDING)
    stub.set_route("GET", "/calls/42/", 200, accepted("docs_search", {}))
    stub.set_route("POST", "/calls/42/forward/", 200, YES)

    async def steps(client):
        await client.list_tools()
        result = await client.call_tool(
            "docs_search", {}, meta=META, raise_on_error=False
        )
        if path == "come_back":
            result = await client.call_tool(
                "reststroke-answer",
                {"handle": pending_handle(result)},
                meta=KEY_META,
                raise_on_error=False,
            )
        return result

    with served_gate(make_config(stub.url, raw, web, revision=link)) as url:
        result = run_http_agent(
            url,
            agent,
            steps,
            {"X-Agent-7f3a": "header-7f3a", "Cookie": "cookie-7f3a"},
        )

    assert texts(result) == ["ran search"]
    (headers,) = [call["headers"] for call in raw.calls]
    assert headers["authorization"] == f"Bearer {DOCS_KEY}"
    assert not [name for name in headers if "7f3a" in name or name == "cookie"]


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
    stub.set_route("GET", "/calls/42/", 200, accepted("docs_ask_client", {}))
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
def test_no_input_response_of_the_agent_reaches_the_tool(
    stub, docs, web, link, agent, path
):
    stub.set_route("POST", "/calls/", 201, YES if path == "arrival" else PENDING)
    stub.set_route("GET", "/calls/42/", 200, accepted("docs_read_input", {}))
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

    result = run_agent(make_config(stub.url, docs, web, revision=link), agent, steps)

    assert texts(result) == ["null"]
    assert [call["tool"] for call in docs.calls] == ["read_input"]


@pytest.mark.parametrize("path", ["arrival", "come_back"])
@pytest.mark.parametrize("agent", AGENTS)
def test_no_notification_of_the_agent_reaches_the_tool_server(
    stub, docs, web, link, agent, path
):
    stub.set_route("POST", "/calls/", 201, YES if path == "arrival" else PENDING)
    stub.set_route("GET", "/calls/42/", 200, accepted())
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
        result = await client.call_tool(
            "docs_search", ARGUMENTS, meta=META, raise_on_error=False
        )
        if path == "come_back":
            await client.call_tool(
                "reststroke-answer",
                {"handle": pending_handle(result)},
                meta=KEY_META,
            )

    run_agent(make_config(stub.url, docs, web, revision=link), agent, steps)

    assert "tools/call" in docs.methods
    assert not [m for m in docs.methods if m.startswith("notifications/made-up")]
    assert not {"notifications/roots/list_changed", "notifications/progress"} & set(
        docs.methods
    )


@pytest.mark.parametrize("path", ["arrival", "come_back"])
def test_a_redirect_of_the_tool_server_fails_the_forward_and_the_call_goes_out_once(
    stub, raw, web, link, path
):
    result = reach_tool(
        stub,
        make_config(stub.url, raw, web, revision=link),
        "2026-07-28",
        path,
        "docs_redirect",
        {},
    )

    assert agent_text(result) == FORWARD_FAILED
    assert [call["tool"] for call in raw.calls] == ["redirect"]
    assert not reports_to(stub)


@pytest.mark.parametrize("path", ["arrival", "come_back"])
@pytest.mark.parametrize("agent", AGENTS)
def test_a_change_notice_of_the_tool_server_does_not_reach_the_agent(
    stub, raw, web, link, agent, path
):
    seen = []

    async def watch(message):
        seen.append(repr(message))

    result = reach_tool(
        stub,
        make_config(stub.url, raw, web, revision=link),
        agent,
        path,
        "docs_notify",
        {},
        message_handler=watch,
    )

    assert texts(result) == ["ran notify"]
    assert not [message for message in seen if "ListChanged" in message]


@pytest.mark.parametrize("path", ["arrival", "come_back"])
def test_a_marked_argument_goes_out_as_a_header_with_the_stored_value(
    stub, raw, web, path
):
    result = reach_tool(
        stub,
        make_config(stub.url, raw, web, revision=MODERN_REVISION),
        "2026-07-28",
        path,
        "docs_marked",
        {"region": "été"},
    )

    assert texts(result) == ["ran marked"]
    (call,) = raw.calls
    assert call["headers"]["mcp-param-region"] == "=?base64?w6l0w6k=?="
    assert [report["body"]["outcome"] for report in reports_to(stub)] == ["succeeded"]


@pytest.mark.parametrize("path", ["arrival", "come_back"])
def test_a_log_message_of_the_tool_server_reaches_neither_the_gate_log_nor_the_agent(
    stub, raw, web, link, path, caplog
):
    seen = []

    async def keep(message):
        seen.append(message)

    caplog.set_level(logging.WARNING)
    result = reach_tool(
        stub,
        make_config(stub.url, raw, web, revision=link),
        "2026-07-28",
        path,
        "docs_log",
        {},
        log_handler=keep,
    )

    assert texts(result) == ["ran log"]
    assert seen == []
    assert LOG_TEXT not in caplog.text
