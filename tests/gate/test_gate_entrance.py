import pytest
from gate_helpers import (
    AGENTS,
    DOCS_KEY,
    META,
    YES,
    make_config,
    reach_tool,
    texts,
    tool_calls,
)
from gate_servers import FakeToolServer
from test_gate_revisions import initialize, post, tool_names, tools_list

from reststroke.gate.revisions import SESSION_REVISION
from reststroke.gate.server import REQUEST_REFUSED_TEXT


def serve_two_versions(mcp):
    @mcp.tool(name="versioned", version="1.0")
    def versioned_old() -> str:
        return "version 1.0"

    @mcp.tool(name="versioned", version="2.0")
    def versioned_new() -> str:
        return "version 2.0"


@pytest.fixture
def versioned_docs():
    with FakeToolServer("docs", DOCS_KEY, setup=serve_two_versions) as server:
        yield server


@pytest.mark.parametrize("path", ["arrival", "come_back"])
@pytest.mark.parametrize("agent", AGENTS)
@pytest.mark.parametrize("chosen", ["1.0", "9.9"])
def test_the_agent_cannot_choose_the_version_of_a_tool(
    stub, versioned_docs, web, agent, path, chosen
):
    result = reach_tool(
        stub,
        make_config(stub.url, versioned_docs, web),
        agent,
        path,
        "docs_versioned",
        {},
        agent_meta={"fastmcp": {"version": chosen}},
    )

    assert texts(result) == ["version 2.0"]
    (call,) = tool_calls(versioned_docs)
    if path == "arrival":
        assert call["meta"]["fastmcp"] == {"version": "2.0"}
    else:
        assert "fastmcp" not in call["meta"]


def entrance_session(url):
    _, headers, _ = initialize(url, SESSION_REVISION)
    return {"Mcp-Session-Id": headers["Mcp-Session-Id"]}


def message(method, params, identifier):
    return {"jsonrpc": "2.0", "id": identifier, "method": method, "params": params}


def assert_lists_tools(url, session):
    status, _, listed = tools_list(url, session)
    assert status == 200
    assert "docs_search" in tool_names(listed)


def test_a_session_goes_on_after_a_refused_request_and_odd_meta(
    stub, docs, web, gate_url
):
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    session = entrance_session(gate_url)
    odd_calls = [
        {"name": "docs_search", "arguments": {"query": "q"}, "_meta": "text"},
        {
            "name": "docs_search",
            "arguments": {"query": "q"},
            "_meta": {**META, "fastmcp": "text"},
        },
    ]

    _, _, refused = post(
        gate_url, message("resources/read", {"uri": "memo://x"}, 10), session
    )
    assert refused["error"]["code"] == -32601
    assert_lists_tools(gate_url, session)

    _, _, odd_meta = post(gate_url, message("tools/call", odd_calls[0], 11), session)
    assert "error" in odd_meta or odd_meta["result"]["isError"]
    assert_lists_tools(gate_url, session)

    _, _, odd_key = post(gate_url, message("tools/call", odd_calls[1], 12), session)
    assert odd_key["result"]["content"][0]["text"] == "found q on docs"
    assert_lists_tools(gate_url, session)

    _, _, answer = post(gate_url, message("tools/call", odd_calls[1], 20), session)
    assert answer["result"]["content"][0]["text"] == "found q on docs"


@pytest.mark.parametrize(
    ("method", "params"),
    [
        ("resources/read", {"uri": "not a uri"}),
        ("resources/read", {"uri": "memo://docs/missing"}),
    ],
    ids=["text-not-a-uri", "unknown-uri"],
)
def test_a_refused_request_gets_the_fixed_error_and_no_tool_server_gets_a_request(
    docs, web, gate_url, method, params
):
    session = entrance_session(gate_url)

    _, _, refused = post(gate_url, message(method, params, 10), session)

    assert refused["error"]["code"] == -32601
    assert refused["error"]["message"] == REQUEST_REFUSED_TEXT
    assert docs.methods == []
    assert web.methods == []
