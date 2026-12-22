import asyncio
import time

import pytest
from fastmcp import Client
from gate_helpers import (
    ARGUMENTS,
    DOCS_KEY,
    FORWARD_FAILED,
    META,
    STABLE_ID,
    YES,
    agent_text,
    logged_fields,
    make_config,
    reach_tool,
    reports_to,
    texts,
    tool_calls,
)

from reststroke.gate.config import ToolServer
from reststroke.gate.revisions import MODERN_REVISION
from reststroke.gate.server import build_gate, tool_client

HANG = 4


def slow_call(stub, docs, web, moment, **options):
    config = make_config(stub.url, docs, web, **options)
    return reach_tool(stub, config, "2025-11-25", moment, "docs_slow", {})


@pytest.mark.parametrize("moment", ["arrival", "come_back"])
def test_a_tool_server_that_hangs_past_its_limit_fails_the_forward_once(
    stub, docs, web, link, moment, caplog
):
    result = slow_call(stub, docs, web, moment, docs_limit=0.5, revision=link)

    assert agent_text(result) == FORWARD_FAILED
    assert [
        record.getMessage()
        for record in caplog.records
        if record.getMessage().startswith("forward to tool server")
    ] == ["forward to tool server docs failed: TimeoutError"]
    assert logged_fields(caplog, "forward_failed") == [
        {
            "reststroke_event": "forward_failed",
            "reststroke_call_id": "42",
            "reststroke_stable_id": STABLE_ID,
            "reststroke_server": "docs",
            "reststroke_error_type": "TimeoutError",
        }
    ]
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
        async with tool_client(server) as client:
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


@pytest.mark.parametrize(
    "fault",
    [{"list_delay": HANG}, {"list_status": 500}],
    ids=["past-the-limit", "fails"],
)
def test_a_list_before_the_come_back_that_fails_or_hangs_gives_no_call_and_no_outcome(
    stub, raw, web, fault
):
    reported = []

    def break_the_list():
        reported.append(len(stub.reports))
        for name, value in fault.items():
            setattr(raw, name, value)

    started = time.monotonic()
    result = reach_tool(
        stub,
        make_config(stub.url, raw, web, docs_limit=0.5, revision=MODERN_REVISION),
        "2026-07-28",
        "come_back",
        "docs_search",
        {},
        before_answer=break_the_list,
    )

    assert agent_text(result) == FORWARD_FAILED
    assert time.monotonic() - started < HANG - 1
    assert raw.calls == []
    assert reports_to(stub) == []
    assert len(stub.reports) == reported[0]


def test_a_tool_that_left_the_list_still_gets_its_accepted_call(stub, raw, web):
    def hide_the_tool():
        raw.hidden.add("search")

    result = reach_tool(
        stub,
        make_config(stub.url, raw, web, revision=MODERN_REVISION),
        "2026-07-28",
        "come_back",
        "docs_search",
        {},
        before_answer=hide_the_tool,
    )

    assert texts(result) == ["ran search"]
    assert [call["tool"] for call in raw.calls] == ["search"]
    assert [report["body"]["outcome"] for report in reports_to(stub)] == ["succeeded"]


@pytest.mark.parametrize(("revision", "pages"), [("2025-11-25", 0), ("2026-07-28", 2)])
def test_a_2026_07_28_link_lists_every_page_before_the_come_back_and_a_2025_11_25_link_none(
    stub, raw, web, revision, pages
):
    before = []
    reported = []

    reach_tool(
        stub,
        make_config(stub.url, raw, web, revision=revision),
        revision,
        "come_back",
        "docs_search",
        {},
        before_answer=lambda: (
            before.append(raw.methods.count("tools/list")),
            reported.append(len(stub.reports)),
        ),
    )

    assert raw.methods.count("tools/list") - before[0] == pages
    assert len(stub.reports) == reported[0]
