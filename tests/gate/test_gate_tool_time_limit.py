import asyncio
import time

import pytest
from fastmcp import Client
from gate_helpers import (
    ARGUMENTS,
    META,
    YES,
    agent_text,
    make_config,
    reach_tool,
    reports_to,
    texts,
    tool_calls,
)

from reststroke.gate.server import build_gate

FORWARD_FAILED = {"answer": "no", "error": "forward_failed"}
LIST_DELAY = 4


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


@pytest.mark.parametrize("listed_first", [False, True], ids=["fresh", "after-list"])
def test_a_tool_server_that_hangs_past_its_limit_on_the_list_stays_closed(
    stub, docs, web, listed_first
):
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    docs.list_delay = LIST_DELAY
    config = make_config(stub.url, docs, web, docs_limit=0.5)

    async def run():
        async with Client(build_gate(config)) as client:
            if listed_first:
                await client.list_tools()
            started = time.monotonic()
            called = await client.call_tool(
                "docs_search", ARGUMENTS, meta=META, raise_on_error=False
            )
            return called, time.monotonic() - started, await client.list_tools()

    called, elapsed, listed = asyncio.run(run())

    assert called.is_error
    assert elapsed < LIST_DELAY - 1
    assert not [tool for tool in listed if tool.name.startswith("docs_")]
    assert tool_calls(docs, web) == []
    assert stub.requests == []
