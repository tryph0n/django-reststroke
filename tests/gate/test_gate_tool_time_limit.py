import asyncio
import time

import pytest
from fastmcp import Client
from gate_helpers import (
    ARGUMENTS,
    DOCS_KEY,
    META,
    YES,
    agent_text,
    make_config,
    reach_tool,
    reports_to,
    texts,
    tool_calls,
)

from reststroke.gate.config import ToolServer
from reststroke.gate.server import (
    TOOL_SERVER_MODE,
    ToolClient,
    build_gate,
    tool_transport,
)

FORWARD_FAILED = {"answer": "no", "error": "forward_failed"}
HANG = 4


def slow_call(stub, docs, web, moment, **options):
    config = make_config(stub.url, docs, web, **options)
    return reach_tool(stub, config, "2025-11-25", moment, "docs_slow", {})


@pytest.mark.parametrize("moment", ["arrival", "come_back"])
def test_a_tool_server_that_hangs_past_its_limit_fails_the_forward_once(
    stub, docs, web, moment
):
    result = slow_call(stub, docs, web, moment, docs_limit=0.5)

    assert agent_text(result) == FORWARD_FAILED
    assert [call["tool"] for call in docs.calls] == ["slow"]
    assert reports_to(stub) == []


def test_with_no_limit_a_slow_tool_call_gets_its_result(stub, docs, web):
    result = slow_call(stub, docs, web, "arrival")

    assert texts(result) == ["slow on docs"]
    assert len(reports_to(stub)) == 1


@pytest.mark.parametrize(
    ("initialize_delay", "list_delay"),
    [(HANG, 0), (0.6, 0.6)],
    ids=["hung-handshake", "handshake-and-list-each-under-the-limit"],
)
def test_the_connect_and_the_list_end_at_one_deadline(
    docs, initialize_delay, list_delay
):
    docs.initialize_delay = initialize_delay
    docs.list_delay = list_delay
    server = ToolServer("docs", docs.url, DOCS_KEY, 1.0)

    async def run():
        async with ToolClient(
            tool_transport(server), mode=TOOL_SERVER_MODE, time_limit=server.time_limit
        ) as client:
            await client.list_tools_mcp()

    started = time.monotonic()
    with pytest.raises(TimeoutError):
        asyncio.run(run())
    assert time.monotonic() - started < HANG - 1


def test_a_tool_server_that_hangs_past_its_limit_on_the_list_stays_closed(
    stub, docs, web
):
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    docs.list_delay = HANG
    config = make_config(stub.url, docs, web, docs_limit=0.5)

    async def run():
        async with Client(build_gate(config)) as client:
            started = time.monotonic()
            called = await client.call_tool(
                "docs_search", ARGUMENTS, meta=META, raise_on_error=False
            )
            return called, time.monotonic() - started, await client.list_tools()

    called, elapsed, listed = asyncio.run(run())

    assert called.is_error
    assert elapsed < HANG - 1
    assert not [tool for tool in listed if tool.name.startswith("docs_")]
    assert tool_calls(docs, web) == []
    assert stub.requests == []
