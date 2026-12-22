import json
import logging
from types import SimpleNamespace

import pytest
from gate_helpers import (
    AGENTS,
    ARGUMENTS,
    DOCS_KEY,
    FORWARD_FAILED,
    META,
    YES,
    make_config,
    reach_tool,
    run_agent,
    texts,
    tool_calls,
)
from gate_servers import RawToolServer, closed_port

from reststroke.gate.revisions import MODERN_REVISION, SESSION_REVISION

OTHER = {SESSION_REVISION: MODERN_REVISION, MODERN_REVISION: SESSION_REVISION}


@pytest.fixture
def modern_only():
    with RawToolServer("docs", DOCS_KEY, speaks=(MODERN_REVISION,)) as server:
        yield server


@pytest.mark.parametrize("agent", AGENTS)
def test_the_list_reaches_a_tool_server_that_speaks_only_2026_07_28(
    stub, modern_only, web, agent
):
    async def steps(client):
        return [tool.name for tool in await client.list_tools()]

    names = run_agent(
        make_config(stub.url, modern_only, web, revision=MODERN_REVISION),
        agent,
        steps,
    )

    assert "docs_search" in names
    assert set(modern_only.asked) == {MODERN_REVISION}
    (docs_report,) = [r["body"] for r in stub.reports if r["body"]["server"] == "docs"]
    assert "search" in [tool["name"] for tool in docs_report["tools"]]


@pytest.mark.parametrize("path", ["arrival", "come_back"])
@pytest.mark.parametrize("agent", AGENTS)
def test_a_call_reaches_a_tool_server_that_speaks_only_2026_07_28(
    stub, modern_only, web, agent, path
):
    result = reach_tool(
        stub,
        make_config(stub.url, modern_only, web, revision=MODERN_REVISION),
        agent,
        path,
        "docs_search",
        {},
    )

    assert texts(result) == ["ran search"]
    assert [call["tool"] for call in modern_only.calls] == ["search"]
    assert set(modern_only.asked) == {MODERN_REVISION}


def test_two_tool_servers_of_one_gate_get_their_own_revision(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    config = make_config(
        stub.url, docs, web, revision=MODERN_REVISION, web_revision=SESSION_REVISION
    )

    async def steps(client):
        await client.list_tools()
        for tool in ("docs_search", "web_search"):
            await client.call_tool(tool, ARGUMENTS, meta=META)

    run_agent(config, SESSION_REVISION, steps)

    assert [call["tool"] for call in tool_calls(docs, web)] == ["search", "search"]
    assert set(docs.versions) == {MODERN_REVISION}
    assert set(web.versions) == {SESSION_REVISION}


def list_lines(caplog):
    return [r.getMessage() for r in caplog.records if "tool list failed" in r.message]


@pytest.mark.parametrize("names_other", [False, True], ids=["bare-400", "names-it"])
@pytest.mark.parametrize("configured", [SESSION_REVISION, MODERN_REVISION])
def test_a_wrong_revision_gives_unknown_tool_no_call_and_one_line_for_each_list(
    stub, web, configured, names_other, caplog
):
    speaks = (OTHER[configured],)
    with RawToolServer("docs", DOCS_KEY, speaks=speaks, names_other=names_other) as raw:
        caplog.set_level(logging.WARNING)
        counts = []

        async def steps(client):
            listed = [tool.name for tool in await client.list_tools()]
            counts.append(len(list_lines(caplog)))
            called = await client.call_tool(
                "docs_search", {}, meta=META, raise_on_error=False
            )
            counts.append(len(list_lines(caplog)))
            return listed, called

        listed, called = run_agent(
            make_config(stub.url, raw, web, revision=configured),
            SESSION_REVISION,
            steps,
        )

    assert not [name for name in listed if name.startswith("docs_")]
    assert called.is_error
    assert "Unknown tool" in texts(called)[0]
    assert raw.calls == []
    assert set(raw.asked) == {configured}
    assert stub.requests == []
    assert counts == [1, 2]
    (line,) = set(list_lines(caplog))
    assert line.startswith(
        f"tool server docs: its tool list failed over MCP {configured}."
    )
    assert f'mcp_revision = "{OTHER[configured]}" in [servers.docs]' in line
    assert "that redirects gives the same line" in line
    assert "Unsupported protocol version" not in line
    assert DOCS_KEY not in caplog.text
    assert raw.url not in caplog.text


def test_a_tool_server_that_is_down_gives_the_same_line(stub, web, caplog):
    down = SimpleNamespace(url=f"http://127.0.0.1:{closed_port()}/mcp")
    caplog.set_level(logging.WARNING)

    async def steps(client):
        return await client.list_tools()

    listed = run_agent(make_config(stub.url, down, web), SESSION_REVISION, steps)

    assert not [tool for tool in listed if tool.name.startswith("docs_")]
    (line,) = [
        r.getMessage() for r in caplog.records if "tool list failed" in r.message
    ]
    assert line.startswith(
        "tool server docs: its tool list failed over MCP 2025-11-25."
    )
    assert "A server that is down, that refuses the key" in line
    assert down.url not in caplog.text


def test_an_older_revision_than_the_named_one_gives_no_tool_and_one_line(
    stub, web, caplog
):
    with RawToolServer("docs", DOCS_KEY, agrees="2025-06-18") as raw:
        caplog.set_level(logging.WARNING)

        async def steps(client):
            listed = [tool.name for tool in await client.list_tools()]
            called = await client.call_tool(
                "docs_search", {}, meta=META, raise_on_error=False
            )
            return listed, called

        listed, called = run_agent(
            make_config(stub.url, raw, web), SESSION_REVISION, steps
        )

    assert not [name for name in listed if name.startswith("docs_")]
    assert "Unknown tool" in texts(called)[0]
    assert raw.calls == []
    assert "tools/list" not in raw.methods
    assert stub.requests == []
    (line,) = set(list_lines(caplog))
    assert line.startswith(
        f"tool server docs: its tool list failed over MCP {SESSION_REVISION}."
    )


@pytest.mark.parametrize("path", ["arrival", "come_back"])
def test_a_tool_server_that_agrees_on_an_older_revision_gets_no_call(stub, web, path):
    with RawToolServer("docs", DOCS_KEY) as raw:
        stub.on_request = lambda method, route: setattr(raw, "agrees", "2025-06-18")

        result = reach_tool(
            stub,
            make_config(stub.url, raw, web),
            SESSION_REVISION,
            path,
            "docs_search",
            {},
        )

    assert result.is_error
    assert json.loads(texts(result)[0]) == FORWARD_FAILED
    assert raw.calls == []
