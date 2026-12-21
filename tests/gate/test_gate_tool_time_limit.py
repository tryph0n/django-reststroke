import asyncio

import pytest
from fastmcp import Client
from gate_helpers import (
    ARGUMENTS,
    META,
    PENDING,
    REFUSAL,
    YES,
    Session,
    accepted,
    agent_text,
    make_config,
    pending_handle,
    reports_to,
    texts,
    tool_calls,
)

from reststroke.gate.server import build_gate

FORWARD_FAILED = {"answer": "no", "error": "forward_failed"}


def route_a_slow_call(stub, moment):
    stub.set_route("POST", "/calls/", 201, YES if moment == "arrival" else PENDING)
    stub.set_route("GET", "/calls/42/", 200, accepted("docs_slow", {}))
    stub.set_route("POST", "/calls/42/forward/", 200, YES)


def run_slow_call(session, moment):
    result = session.arrive(arguments={}, tool="docs_slow")
    if moment == "come_back":
        result = session.come_back(pending_handle(result))
    return result


@pytest.mark.parametrize("moment", ["arrival", "come_back"])
def test_a_tool_server_that_hangs_past_its_limit_fails_the_forward_once(
    stub, docs, web, moment
):
    route_a_slow_call(stub, moment)
    session = Session(make_config(stub.url, docs, web, docs_limit=0.5))

    result = run_slow_call(session, moment)

    assert agent_text(result) == FORWARD_FAILED
    assert [call["tool"] for call in docs.calls] == ["slow"]
    assert reports_to(stub) == []


def test_with_no_limit_a_slow_tool_call_gets_its_result(stub, docs, web):
    route_a_slow_call(stub, "arrival")
    session = Session(make_config(stub.url, docs, web))

    result = run_slow_call(session, "arrival")

    assert texts(result) == ["slow on docs"]
    assert len(reports_to(stub)) == 1


def test_a_tool_server_that_hangs_past_its_limit_on_the_list_stays_closed(
    stub, docs, web
):
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    docs.list_delay = 3
    config = make_config(stub.url, docs, web, docs_limit=0.5)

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
    assert [r["path"] for r in stub.requests] == []
