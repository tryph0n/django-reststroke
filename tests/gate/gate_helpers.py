import asyncio
import json
from datetime import UTC, datetime

import pytest
from agents import agent_key
from fastmcp import Client
from fastmcp.client.elicitation import ElicitResult
from fastmcp.exceptions import McpError
from gate_keys import GATE_KEY

from reststroke.gate.config import GateConfig, ToolServer
from reststroke.gate.server import META_PREFIX, build_gate

DOCS_KEY = "docs-key-7f3a"


WEB_KEY = "web-key-7f3a"


REFUSAL = {"answer": "no", "error": "no_answer"}


FIELDS = {
    "agent_key": agent_key("assistant"),
    "requester": "requester",
    "session_reference": "session-7f3a",
    "origin_reference": "origin-7f3a",
    "requester_message": "text-message-7f3a",
    "justification": "text-justification-7f3a",
    "evidence": "text-evidence-7f3a",
}


META = {META_PREFIX + name: value for name, value in FIELDS.items()}


KEY_META = {META_PREFIX + "agent_key": FIELDS["agent_key"]}


ARGUMENTS = {"query": "été", "limit": 10}


RECORDED = "recorded-7f3a"


YES = {"call": "42", "answer": "yes", "requester": RECORDED}


DEADLINE = "2100-01-01T00:00:00+00:00"


PENDING = {"call": "42", "answer": "pending", "deadline": DEADLINE}


# The time of the gate at the deadline: now or past counts as past, as in
# reststroke.
AT_DEADLINE = datetime(2100, 1, 1, tzinfo=UTC)


EXPIRED = {"answer": "no", "error": "call_expired"}


def make_config(url, docs, web, time_limit=5.0, **options):
    return GateConfig(
        reststroke_url=url,
        reststroke_key=GATE_KEY,
        time_limit=time_limit,
        servers=(
            ToolServer("docs", docs.url, DOCS_KEY),
            ToolServer("web", web.url, WEB_KEY),
        ),
        **options,
    )


def call_gate(config, tool="docs_search", arguments=ARGUMENTS, meta=META):
    async def run():
        async with Client(build_gate(config)) as client:
            return await client.call_tool(
                tool, arguments, meta=meta, raise_on_error=False
            )

    return asyncio.run(run())


def texts(result):
    return [block.text for block in result.content]


def agent_text(result):
    assert result.is_error
    return json.loads(texts(result)[0])


def tool_calls(*servers):
    return [call for server in servers for call in server.calls]


class Session:
    """One gate that lives through several calls, as a real gate does."""

    def __init__(self, config):
        self.gate = build_gate(config)

    def call(self, tool, arguments, meta=None):
        async def run():
            async with Client(self.gate) as client:
                return await client.call_tool(
                    tool, arguments, meta=meta, raise_on_error=False
                )

        return asyncio.run(run())

    def arrive(self, arguments=ARGUMENTS, tool="docs_search"):
        return self.call(tool, arguments, META)

    def come_back(self, handle, meta=KEY_META):
        return self.call("reststroke-answer", {"handle": handle}, meta)

    def cancelled_come_back(self, handle, wait=0.3):
        """Come back, then stop waiting after ``wait`` seconds: the client cancels."""

        async def run():
            async with Client(self.gate) as client:
                with pytest.raises(McpError):
                    await client.call_tool(
                        "reststroke-answer",
                        {"handle": handle},
                        meta=KEY_META,
                        timeout=wait,
                    )

        asyncio.run(run())


def pending_handle(result):
    body = agent_text(result)
    assert body["answer"] == "pending"
    assert body["next"]
    return body["handle"]


def assert_still_pending(result, handle):
    body = agent_text(result)
    assert body["answer"] == "pending"
    assert body["handle"] == handle
    assert body["deadline"] == DEADLINE


def served_definition(server, name):
    """Return the definition of the tool ``name`` that ``server`` serves, as stored."""

    async def run():
        async with Client(server.url) as client:
            return await client.list_tools()

    (tool,) = [tool for tool in asyncio.run(run()) if tool.name == name]
    return tool.model_dump(
        mode="json", by_alias=True, exclude_none=True, exclude={"name"}
    )


def forwards_to(stub):
    return [r for r in stub.requests if r["path"].endswith("/forward/")]


def reports_to(stub):
    return [r for r in stub.requests if r["path"].endswith("/outcome/")]


async def decline_input(message, response_type, params, context):
    return ElicitResult(action="decline")


AGENTS = {
    "2025-11-25": {"mode": "legacy"},
    "2026-07-28": {"mode": "auto", "elicitation_handler": decline_input},
}


def run_agent(config, agent, steps, **options):
    """Run ``steps`` with a client of the given agent revision on the gate."""

    async def run():
        async with Client(build_gate(config), **AGENTS[agent], **options) as client:
            return await steps(client)

    return asyncio.run(run())


def reach_tool(stub, config, agent, path, tool, arguments, **options):
    """List the tools, then call ``tool`` on the arrival path or the come-back path."""
    stub.set_route("POST", "/calls/", 201, YES if path == "arrival" else PENDING)
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)

    async def steps(client):
        await client.list_tools()
        result = await client.call_tool(
            tool, arguments, meta=META, raise_on_error=False
        )
        if path == "come_back":
            handle = pending_handle(result)
            result = await client.call_tool(
                "reststroke-answer",
                {"handle": handle},
                meta=KEY_META,
                raise_on_error=False,
            )
        return result

    return run_agent(config, agent, steps, **options)


JSON_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
}


MODERN_META = {
    "io.modelcontextprotocol/clientInfo": {"name": "probe", "version": "1"},
    "io.modelcontextprotocol/clientCapabilities": {},
}


def initialize_message(revision):
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": revision,
            "capabilities": {},
            "clientInfo": {"name": "probe", "version": "1"},
        },
    }
