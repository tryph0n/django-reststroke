import asyncio

import pytest
from fastmcp import Client
from gate_helpers import (
    AGENTS,
    META,
    YES,
    make_config,
    reach_tool,
    reports_to,
    run_agent,
    texts,
)
from gate_servers import REF_SCHEMA, RICH_CONTENT
from mcp.types import SERVER_INFO_META_KEY

from reststroke.gate.revisions import MODERN_REVISION
from reststroke.gate.server import build_gate


def blocks(result):
    return [
        block.model_dump(by_alias=True, exclude_none=True) for block in result.content
    ]


def outcomes(stub):
    return [report["body"]["outcome"] for report in reports_to(stub)]


@pytest.mark.parametrize("agent", AGENTS)
def test_a_definition_with_refs_reaches_the_agent_and_the_report_as_served(
    stub, raw, web, link, agent
):
    async def steps(client):
        return await client.list_tools()

    tools = run_agent(make_config(stub.url, raw, web, revision=link), agent, steps)

    (listed,) = [tool for tool in tools if tool.name == "docs_refs"]
    assert listed.input_schema == REF_SCHEMA
    assert listed.output_schema == REF_SCHEMA
    (report,) = [r for r in stub.reports if r["body"]["server"] == "docs"]
    (reported,) = [t for t in report["body"]["tools"] if t["name"] == "refs"]
    assert reported["inputSchema"] == REF_SCHEMA
    assert reported["outputSchema"] == REF_SCHEMA


@pytest.mark.parametrize("path", ["arrival", "come_back"])
@pytest.mark.parametrize("agent", AGENTS)
def test_a_tool_error_reaches_the_agent_as_sent_with_one_outcome(
    stub, raw, web, link, agent, path
):
    result = reach_tool(
        stub,
        make_config(stub.url, raw, web, revision=link),
        agent,
        path,
        "docs_rich_error",
        {},
    )

    assert result.is_error
    assert blocks(result) == RICH_CONTENT
    assert result.structured_content == {"n": 1}
    assert result.meta["com.example/trace"] == "trace-7f3a"
    assert outcomes(stub) == ["failed"]
    assert len(raw.calls) == 1


@pytest.mark.parametrize("path", ["arrival", "come_back"])
@pytest.mark.parametrize("agent", AGENTS)
def test_a_tool_error_with_no_content_reaches_the_agent_as_sent(
    stub, raw, web, link, agent, path
):
    result = reach_tool(
        stub,
        make_config(stub.url, raw, web, revision=link),
        agent,
        path,
        "docs_empty_error",
        {},
    )

    assert result.is_error
    assert result.content == []
    assert outcomes(stub) == ["failed"]


@pytest.mark.parametrize("path", ["arrival", "come_back"])
@pytest.mark.parametrize("agent", AGENTS)
def test_a_result_with_a_meta_reaches_the_agent_as_sent_and_names_the_gate(
    stub, raw, web, link, agent, path
):
    result = reach_tool(
        stub,
        make_config(stub.url, raw, web, revision=link),
        agent,
        path,
        "docs_with_meta",
        {},
    )

    assert not result.is_error
    assert result.structured_content == {"n": 1}
    assert result.meta["com.example/trace"] == "trace-7f3a"
    gate = {"name": "reststroke-gate"}
    assert result.meta.get(SERVER_INFO_META_KEY, gate)["name"] == "reststroke-gate"
    assert outcomes(stub) == ["succeeded"]


@pytest.mark.parametrize("path", ["arrival", "come_back"])
@pytest.mark.parametrize("agent", AGENTS)
def test_a_structured_content_that_is_a_list_reaches_the_agent_on_a_modern_link(
    stub, raw, web, agent, path
):
    result = reach_tool(
        stub,
        make_config(stub.url, raw, web, revision=MODERN_REVISION),
        agent,
        path,
        "docs_list_result",
        {},
    )

    assert not result.is_error
    assert [block.text for block in result.content] == ["ran list_result"]
    assert (
        result.structured_content
        == {
            "2025-11-25": {"result": [1, "a"]},
            "2026-07-28": [1, "a"],
        }[agent]
    )
    assert outcomes(stub) == ["succeeded"]


def test_agents_that_list_and_call_together_each_get_the_answer_of_their_call(
    stub, docs, web, link
):
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    gate = build_gate(make_config(stub.url, docs, web, revision=link))

    async def one_agent(agent, query):
        async with Client(gate, **AGENTS[agent]) as client:
            await client.list_tools()
            result = await client.call_tool(
                "docs_search", {"query": query}, meta=META, raise_on_error=False
            )
            return texts(result)

    async def together():
        return await asyncio.gather(
            *(
                one_agent(agent, f"{agent}-{number}")
                for number in range(3)
                for agent in AGENTS
            )
        )

    answers = asyncio.run(together())

    expected = [[f"found {agent}-{n} on docs"] for n in range(3) for agent in AGENTS]
    assert answers == expected


@pytest.mark.parametrize("path", ["arrival", "come_back"])
@pytest.mark.parametrize("agent", AGENTS)
def test_an_object_result_of_a_tool_with_a_non_object_output_schema_is_as_at_the_arrival(
    stub, raw, web, agent, path
):
    result = reach_tool(
        stub,
        make_config(stub.url, raw, web, revision=MODERN_REVISION),
        agent,
        path,
        "docs_any_shape",
        {},
    )

    assert not result.is_error
    assert (
        result.structured_content
        == {
            "2025-11-25": {"result": {"n": "x"}},
            "2026-07-28": {"n": "x"},
        }[agent]
    )
