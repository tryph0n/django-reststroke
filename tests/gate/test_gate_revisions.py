import json
import urllib.error
import urllib.request
from importlib.metadata import version

import pytest
from gate_helpers import (
    AGENT_AUTH,
    AGENTS,
    initialize_message,
    make_config,
    reach_tool,
    texts,
)

from reststroke.gate.revisions import MODERN_REVISION, SESSION_REVISION
from reststroke.gate.server import REQUEST_REFUSED_TEXT

JSON_HEADERS = {
    **AGENT_AUTH,
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
}

MODERN_META = {
    "io.modelcontextprotocol/clientInfo": {"name": "probe", "version": "1"},
    "io.modelcontextprotocol/clientCapabilities": {},
}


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
