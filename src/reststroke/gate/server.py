"""The MCP server of the gate: one proxy for each tool server.

The agent sees the tools as ``<server>_<tool>``. Each call carries its agent
fields in the ``_meta`` of ``tools/call``, under the keys ``META_PREFIX`` plus
the field name. The gate asks reststroke for the answer, and it forwards the
call to the tool only on "yes".
"""

import json

from fastmcp import FastMCP
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.exceptions import ToolError
from fastmcp.server import create_proxy
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.server.providers.proxy import ProxyClient
from fastmcp.tools.base import ToolResult

from reststroke.gate.client import NO_ANSWER, send_call
from reststroke.gate.config import GateConfig, ToolServer

META_PREFIX = "io.github.tryph0n.reststroke/"

REQUIRED_FIELDS = ("agent", "requester", "session_reference", "origin_reference")
OPTIONAL_FIELDS = ("requester_message", "justification", "evidence")


def tool_transport(server: ToolServer) -> StreamableHttpTransport:
    """Return the transport to a tool server; the only place that sends its key."""
    return StreamableHttpTransport(
        server.url, headers={"Authorization": f"Bearer {server.key}"}
    )


def _refuse(**result: object) -> ToolError:
    return ToolError(json.dumps({"answer": "no", **result}))


class GateMiddleware(Middleware):
    """Ask reststroke before a call reaches the tool server ``server_name``."""

    def __init__(self, server_name: str, config: GateConfig) -> None:
        self.server_name = server_name
        self.config = config

    async def on_call_tool(
        self,
        context: MiddlewareContext,
        call_next: CallNext,
    ) -> ToolResult:
        """Forward the call on "yes"; otherwise raise the answer as a tool error."""
        request_context = context.fastmcp_context.request_context
        meta = request_context.meta
        if meta is None:
            meta = {}
        body: dict[str, object] = {}
        for field in REQUIRED_FIELDS:
            value = meta.get(META_PREFIX + field)
            if not isinstance(value, str) or not value:
                raise _refuse(error="missing_field", field=field)
            body[field] = value
        for field in OPTIONAL_FIELDS:
            value = meta.get(META_PREFIX + field)
            if isinstance(value, str):
                body[field] = value
        body["server"] = self.server_name
        body["tool"] = context.message.name
        body["arguments"] = context.message.arguments or {}
        answer = await send_call(self.config, body)
        if answer.answer == "yes":
            for key in [key for key in meta if key.startswith(META_PREFIX)]:
                del meta[key]
            return await call_next(context)
        if answer.answer == "pending":
            raise ToolError(json.dumps({"answer": "pending"}))
        if answer.error:
            raise _refuse(error=NO_ANSWER)
        raise _refuse(reason=answer.reason)


def build_gate(config: GateConfig) -> FastMCP:
    """Return the gate: one proxy with its middleware for each tool server."""
    gate = FastMCP("reststroke-gate")
    for server in config.servers:
        proxy = create_proxy(
            ProxyClient(tool_transport(server), forward_incoming_headers=False),
            name=server.name,
        )
        proxy.add_middleware(GateMiddleware(server.name, config))
        gate.mount(proxy, namespace=server.name)
    return gate
