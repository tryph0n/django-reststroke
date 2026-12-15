import asyncio
import json

import pytest
from fastmcp import Client
from fastmcp.client.elicitation import ElicitResult
from gate_helpers import (
    AGENTS,
    ARGUMENTS,
    KEY_META,
    META,
    PENDING,
    YES,
    accepted,
    agent_text,
    make_config,
    pending_handle,
    reach_tool,
    reports_to,
    run_agent,
    texts,
)
from mcp.types import (
    Notification,
    ProgressNotification,
    ProgressNotificationParams,
    RootsListChangedNotification,
)

from reststroke.gate.server import build_gate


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
def test_no_input_response_of_the_agent_reaches_the_tool(stub, docs, web, agent, path):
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

    result = run_agent(make_config(stub.url, docs, web), agent, steps)

    assert texts(result) == ["null"]
    assert [call["tool"] for call in docs.calls] == ["read_input"]


@pytest.mark.parametrize("agent", AGENTS)
def test_no_notification_of_the_agent_reaches_the_tool_server(stub, docs, web, agent):
    stub.set_route("POST", "/calls/", 201, YES)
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
        await client.call_tool("docs_search", ARGUMENTS, meta=META)

    run_agent(make_config(stub.url, docs, web), agent, steps)

    assert "tools/call" in docs.methods
    assert not [m for m in docs.methods if m.startswith("notifications/made-up")]
    assert not {"notifications/roots/list_changed", "notifications/progress"} & set(
        docs.methods
    )
