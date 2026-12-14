import asyncio
import re
import threading

import pytest
from agents import make_agent
from declarations import OPEN
from fastmcp import Client
from fastmcp.exceptions import McpError
from gate_helpers import (
    ARGUMENTS,
    DOCS_KEY,
    META,
    REFUSAL,
    YES,
    Session,
    agent_text,
    call_gate,
    make_config,
    served_definition,
    texts,
    tool_calls,
)
from gate_keys import GATE_KEY
from gate_servers import FakeToolServer, closed_port
from requesters import make_requester
from rules import rule_in_force
from tools import reviewed_tool

from reststroke.gate.server import REQUEST_REFUSED_TEXT, build_gate
from reststroke.models import Call, Rule


def offer_more_than_tools(mcp):
    @mcp.resource("memo://one")
    def memo() -> str:
        return "resource-text-7f3a"

    @mcp.resource("record://{identifier}")
    def record(identifier: str) -> str:
        return f"record-text-7f3a {identifier}"

    @mcp.prompt
    def greet(name: str) -> str:
        return "prompt-text-7f3a"


@pytest.fixture
def rich_docs():
    with FakeToolServer("docs", DOCS_KEY, setup=offer_more_than_tools) as server:
        yield server


REFUSED_REQUESTS = {
    "resources/list": lambda client: client.list_resources(),
    "resources/templates/list": lambda client: client.list_resource_templates(),
    "resources/read": lambda client: client.read_resource("memo://docs/one"),
    "resources/read on a template": lambda client: client.read_resource(
        "record://docs/42"
    ),
    "prompts/list": lambda client: client.list_prompts(),
    "prompts/get": lambda client: client.get_prompt("docs_greet", {"name": "x"}),
    "completion/complete": lambda client: client.complete(
        {"type": "ref/prompt", "name": "docs_greet"}, {"name": "name", "value": "x"}
    ),
}


@pytest.mark.parametrize("case", REFUSED_REQUESTS)
def test_a_request_other_than_the_list_and_the_calls_is_refused(
    stub, rich_docs, web, case
):
    config = make_config(stub.url, rich_docs, web)

    async def run():
        async with Client(build_gate(config)) as client:
            return await REFUSED_REQUESTS[case](client)

    with pytest.raises(McpError, match=re.escape(REQUEST_REFUSED_TEXT)):
        asyncio.run(run())

    assert not {
        "resources/list",
        "resources/templates/list",
        "resources/read",
        "prompts/list",
        "prompts/get",
        "completion/complete",
    } & set(rich_docs.methods)
    assert stub.requests == []


def test_a_session_of_protocol_2025_11_25_starts_pings_and_lists_the_tools(
    stub, docs, web
):
    config = make_config(stub.url, docs, web)

    async def run():
        async with Client(build_gate(config), mode="legacy") as client:
            return (
                client.protocol_version,
                await client.ping(),
                await client.list_tools(),
            )

    version, pinged, tools = asyncio.run(run())

    assert version == "2025-11-25"
    assert pinged is True
    assert {"docs_search", "docs_fail", "web_search"} <= {tool.name for tool in tools}


def test_the_agent_sees_only_the_served_tools_that_reststroke_stored(stub, docs, web):
    stored = {"web"}
    stub.set_route(
        "POST", "/tools/", lambda body: 200 if body["server"] in stored else 400, {}
    )
    config = make_config(stub.url, docs, web)

    async def run():
        async with Client(build_gate(config)) as client:
            listed = await client.list_tools()
        async with Client(docs.url) as client:
            served = await client.list_tools()
        return listed, served

    listed, served = asyncio.run(run())

    assert {tool.name.partition("_")[0] for tool in listed} == stored | {
        "reststroke-answer"
    }
    reports = {report["body"]["server"]: report["body"] for report in stub.reports}
    assert set(reports) == {"docs", "web"}
    assert reports["docs"]["tools"] == [
        tool.model_dump(mode="json", by_alias=True, exclude_none=True)
        for tool in served
    ]


NOTICE_PATH = "/reststroke/tools/refused/"


ARRIVAL_PATH = "/reststroke/calls/"


def notices_to(stub):
    return [r for r in stub.requests if r["path"] == NOTICE_PATH]


def arrivals_to(stub):
    return [r for r in stub.requests if r["path"] == ARRIVAL_PATH]


def test_the_first_call_after_a_start_reports_before_its_arrival(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    seen = []
    stub.on_request = lambda method, path: seen.append((path, len(stub.reports)))
    config = make_config(stub.url, docs, web)

    async def two_calls():
        async with Client(build_gate(config)) as client:
            started = len(stub.reports)
            await client.call_tool("docs_search", ARGUMENTS, meta=META)
            between = len(stub.reports)
            await client.call_tool("docs_search", ARGUMENTS, meta=META)
            return started, between

    # The second gate is the same gate after a stop or a crash.
    for _ in range(2):
        seen.clear()
        started, between = asyncio.run(two_calls())
        assert [n for path, n in seen if path == ARRIVAL_PATH] == [started + 1, between]
        assert stub.reports[started]["body"]["server"] == "docs"
    assert len(docs.calls) == 4


# The answer of reststroke to the report of the tools of docs, and the code of
# the notice; None for an unknown outcome, which sends no notice.
REPORT_ENDS = {
    "400-code": (400, {"error": "invalid_field"}, 0, "invalid_field"),
    "400-no-json": (400, b"<h1>Bad Request (400)</h1>", 0, "status_400"),
    "400-code-outside-pattern": (400, {"error": "bad code"}, 0, "status_400"),
    "400-json-too-deep": (400, b"[" * 100_000, 0, "status_400"),
    "422-code": (422, {"error": "invalid_field"}, 0, "invalid_field"),
    "413": (413, b"", 0, "status_413"),
    "415": (415, {"error": "unsupported_media_type"}, 0, "unsupported_media_type"),
    "500": (500, b"", 0, None),
    "404": (404, b"", 0, None),
    "time-limit": (200, {}, 1, None),
    "closed-port": (None, None, 0, None),
}


@pytest.mark.parametrize("case", REPORT_ENDS)
def test_a_report_not_stored_refuses_the_call_and_a_refusal_sends_a_notice(
    stub, docs, web, case
):
    status, body, delay, code = REPORT_ENDS[case]
    only_docs = lambda sent: status if sent["server"] == "docs" else 200
    stub.set_route("POST", "/tools/", only_docs, body, delay=delay)
    stub.set_route("POST", "/tools/refused/", 200, {})
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    url = stub.url if status else f"http://127.0.0.1:{closed_port()}/reststroke/"
    config = make_config(url, docs, web, time_limit=0.5)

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
    refused = [r for r in stub.reports if r["body"]["server"] == "docs"] if code else []
    notice = {"server": "docs", "code": code}
    assert [(r["path"], r["body"]) for r in stub.requests] == [
        (NOTICE_PATH, notice)
    ] * len(refused)
    assert all(
        r["headers"]["authorization"] == f"Bearer {GATE_KEY}" for r in stub.requests
    )


@pytest.mark.parametrize("status", [400, 500], ids=["refused", "unknown"])
def test_after_a_report_not_stored_a_stored_report_lets_the_call_go(
    stub, docs, web, status
):
    stub.set_route("POST", "/tools/", status, {})
    stub.set_route("POST", "/tools/refused/", 200, {})
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    session = Session(make_config(stub.url, docs, web))

    assert agent_text(session.arrive()) == REFUSAL
    stub.set_route("POST", "/tools/", 200, {})

    assert texts(session.arrive()) == ["found été on docs"]
    assert len(arrivals_to(stub)) == 1


def test_a_failed_list_of_the_tool_server_leaves_the_server_closed(stub, docs, web):
    stub.set_route("POST", "/tools/", 500, {})
    stub.set_route("POST", "/calls/", 201, YES)
    session = Session(make_config(stub.url, docs, web))
    session.arrive()
    # The proxy still finds the tool in its cache, so the call reaches the gate.
    docs.stop()
    stub.set_route("POST", "/tools/", 200, {})

    assert agent_text(session.arrive()) == REFUSAL
    assert len(stub.reports) == 1
    assert arrivals_to(stub) == []


def test_a_call_cancelled_while_the_report_waits_leaves_the_server_closed(
    stub, docs, web
):
    reached = threading.Event()
    stub.set_route("POST", "/tools/", lambda sent: reached.set() or 200, {}, delay=2)
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    session = Session(make_config(stub.url, docs, web))

    async def cancelled():
        async with Client(session.gate) as client:
            with pytest.raises(McpError):
                await client.call_tool("docs_search", ARGUMENTS, meta=META, timeout=1)

    asyncio.run(cancelled())
    assert reached.is_set()
    stub.set_route("POST", "/tools/", 200, {})
    seen = []
    stub.on_request = lambda method, path: seen.append((path, len(stub.reports)))

    assert texts(session.arrive()) == ["found été on docs"]
    assert seen[0] == (ARRIVAL_PATH, 2)


NOTICE_FAILURES = {"500": (500, b"", 0), "time-limit": (200, {}, 1)}


@pytest.mark.parametrize("failure", NOTICE_FAILURES)
def test_a_failed_notice_is_logged_and_the_next_call_sends_it_again(
    stub, docs, web, failure, caplog
):
    stub.set_route("POST", "/tools/", 400, {"error": "invalid_field"})
    stub.set_route("POST", "/tools/refused/", *NOTICE_FAILURES[failure])
    session = Session(make_config(stub.url, docs, web, time_limit=0.5))

    first = session.arrive()
    lines = [r for r in caplog.records if "did not take the notice" in r.message]
    second = session.arrive()

    assert agent_text(first) == agent_text(second) == REFUSAL
    assert [(r.levelname, "server=docs" in r.message) for r in lines] == [
        ("WARNING", True)
    ]
    assert len(stub.reports) == len(notices_to(stub)) == 2
    assert arrivals_to(stub) == []


@pytest.mark.django_db(transaction=True)
def test_a_real_reststroke_forgets_the_tools_after_a_report_over_the_body_limit(
    live_server, docs, web, settings, caplog
):
    make_agent()
    tool = reviewed_tool(
        server="docs",
        name="search",
        sends_data_out=False,
        arguments=OPEN,
        definition=served_definition(docs, "search"),
    )
    make_requester(tool)
    rule_in_force(tool, Rule.Effect.ACCEPT)
    # Above the size of the notice, below the size of the report of docs.
    settings.DATA_UPLOAD_MAX_MEMORY_SIZE = 1000

    result = call_gate(make_config(live_server.url + "/reststroke/", docs, web))

    assert agent_text(result) == REFUSAL
    assert docs.calls == []
    assert not Call.objects.exists()
    tool.refresh_from_db()
    assert tool.definition == {}
    assert tool.to_review
    assert "server='docs' code=status_400" in caplog.text
