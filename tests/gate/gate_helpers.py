import asyncio
import json
import threading
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import partial

import pytest
import uvicorn
from agents import agent_key
from fastmcp import Client
from fastmcp.client.elicitation import ElicitResult
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.exceptions import McpError
from gate_keys import GATE_KEY, HANDLE_SECRET
from gate_servers import bound_socket

from reststroke.gate.agent_key import http_middleware
from reststroke.gate.config import GateConfig, ToolServer
from reststroke.gate.revisions import SESSION_REVISION
from reststroke.gate.server import META_PREFIX, build_gate, host_check_options

DOCS_KEY = "docs-key-7f3a"


WEB_KEY = "web-key-7f3a"


REFUSAL = {"answer": "no", "error": "no_answer"}

FORWARD_FAILED = {"answer": "no", "error": "forward_failed"}


FIELDS = {
    "agent_key": agent_key("assistant"),
    "requester": "requester",
    "session_reference": "session-7f3a",
    "origin_reference": "origin-7f3a",
    "requester_message": "text-message-7f3a",
    "justification": "text-justification-7f3a",
    "evidence": "text-evidence-7f3a",
}


# What the program of an agent sends on each HTTP request.
AGENT_AUTH = {"Authorization": f"Bearer {FIELDS['agent_key']}"}


META = {META_PREFIX + name: value for name, value in FIELDS.items()}


KEY_META = {META_PREFIX + "agent_key": FIELDS["agent_key"]}


ARGUMENTS = {"query": "été", "limit": 10}


RECORDED = FIELDS["requester"]


STABLE_ID = "6f1c2d3e-0a4b-4c5d-8e9f-7a3f00000042"


YES = {"call": "42", "answer": "yes", "requester": RECORDED, "stable_id": STABLE_ID}


def accepted(tool="docs_search", arguments=ARGUMENTS, requester=FIELDS["requester"]):
    """Return the later answer "yes" of an accepted call, with its stored content."""
    prefix, _, name = tool.partition("_")
    return {
        "call": "42",
        "answer": "yes",
        "server": prefix,
        "tool": name,
        "arguments": arguments,
        "requester": requester,
    }


ACCEPTED = accepted()


DEADLINE = "2100-01-01T00:00:00+00:00"


PENDING = {"call": "42", "answer": "pending", "deadline": DEADLINE}


# The time of the gate at the deadline: now or past counts as past, as in
# reststroke.
AT_DEADLINE = datetime(2100, 1, 1, tzinfo=UTC)


EXPIRED = {"answer": "no", "error": "call_expired"}


def make_config(
    url,
    docs,
    web,
    time_limit=5.0,
    docs_limit=None,
    revision=SESSION_REVISION,
    web_revision=None,
    **options,
):
    """Return the config of a gate over ``docs`` and ``web``.

    ``revision`` is the ``mcp_revision`` of ``docs`` and, with no
    ``web_revision``, of ``web``: the key that a host writes in each table.
    """
    return GateConfig(
        reststroke_url=url,
        reststroke_key=GATE_KEY,
        handle_secret=HANDLE_SECRET,
        time_limit=time_limit,
        servers=(
            ToolServer("docs", docs.url, DOCS_KEY, docs_limit, revision),
            ToolServer("web", web.url, WEB_KEY, None, web_revision or revision),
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


def logged_fields(caplog, event):
    """Return the ``reststroke_*`` attributes of each record with the code ``event``."""
    return [
        {k: v for k, v in vars(record).items() if k.startswith("reststroke_")}
        for record in caplog.records
        if getattr(record, "reststroke_event", None) == event
    ]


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


def run_agent(config, agent, steps, client_class=Client, **options):
    """Run ``steps`` with a client of the given agent revision on the gate.

    An option replaces the setting of the agent revision that has the same name.
    """

    async def run():
        async with client_class(
            build_gate(config), **{**AGENTS[agent], **options}
        ) as client:
            return await steps(client)

    return asyncio.run(run())


def reach_tool(
    stub,
    config,
    agent,
    path,
    tool,
    arguments,
    agent_meta=None,
    before_answer=None,
    **options,
):
    """List the tools, then call ``tool`` on the arrival path or the come-back path.

    ``agent_meta`` is more ``_meta`` that the agent sends on each call.
    ``before_answer``, if given, runs after the pending answer and before the
    come back.
    """
    stub.set_route("POST", "/calls/", 201, YES if path == "arrival" else PENDING)
    stub.set_route("GET", "/calls/42/", 200, accepted(tool, arguments))
    stub.set_route("POST", "/calls/42/forward/", 200, YES)

    async def steps(client):
        await client.list_tools()
        result = await client.call_tool(
            tool, arguments, meta={**META, **(agent_meta or {})}, raise_on_error=False
        )
        if path == "come_back":
            handle = pending_handle(result)
            if before_answer is not None:
                before_answer()
            result = await client.call_tool(
                "reststroke-answer",
                {"handle": handle},
                meta={**KEY_META, **(agent_meta or {})},
                raise_on_error=False,
            )
        return result

    return run_agent(config, agent, steps, **options)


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


@contextmanager
def served_gate(config):
    """Serve the gate over HTTP in a thread; yield its URL."""
    sock = bound_socket()
    port = sock.getsockname()[1]
    app = build_gate(config).http_app(
        **host_check_options(config), middleware=http_middleware(config)
    )
    http = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    )
    thread = threading.Thread(target=partial(http.run, sockets=[sock]), daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not http.started:
        assert time.monotonic() < deadline, "the gate did not start"
        time.sleep(0.02)
    try:
        yield f"http://127.0.0.1:{port}/mcp"
    finally:
        http.should_exit = True
        thread.join()


def run_http_agent(url, agent, steps, headers):
    """Run ``steps`` with a client of the given revision that sends ``headers``."""

    async def run():
        transport = StreamableHttpTransport(url, headers={**AGENT_AUTH, **headers})
        async with Client(transport, **AGENTS[agent]) as client:
            return await steps(client)

    return asyncio.run(run())
