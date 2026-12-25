"""Recipe: connect Pydantic AI to the gate.

The toolset sends the agent key as bearer token, and a ``process_tool_call``
hook puts the fields of the gate in the ``_meta`` of each call. When the gate
says that a person has not decided yet, the hook comes back in code with the
helper of the package and returns the final answer, so the model makes no
request while the call waits, up to ``wait_limit`` or the deadline of the call.
"""

from dataclasses import dataclass
from typing import Any

from fastmcp.client.transports import StreamableHttpTransport
from pydantic_ai import RunContext, ToolFailed
from pydantic_ai.mcp import CallToolFunc, MCPToolset, ToolResult

from reststroke.gate.agent_side import (
    GateConnection,
    pending_text_body,
    wait_for_decision,
)
from reststroke.gate.names import META_PREFIX


@dataclass(frozen=True)
class RunInfo:
    """What the program knows about the run; the run dependencies carry it."""

    requester: str
    session_reference: str
    origin_reference: str


def build_gate_toolset(
    gate_url: str,
    agent_key: str,
    *,
    poll_interval: float = 2.0,
    wait_limit: float = 600.0,
) -> MCPToolset:
    """Return the toolset of the gate, for ``Agent(toolsets=[...])``.

    The run gets a ``RunInfo`` as its ``deps``. The gate gives ``no`` and
    ``pending`` as tool errors. The hook waits for ``pending`` in code, so the
    model makes no request while the call waits. A refusal, or a wait that ends
    with no decision (the deadline of the call, or ``wait_limit``), is raised as
    ``ToolFailed``; ``tool_error_behavior='failed'`` gives it, and the error text
    of a tool, to the model as a failed result, where the default ``'retry'``
    would ask the model to correct a call that it cannot correct.
    """
    transport = StreamableHttpTransport(gate_url, auth=agent_key)

    async def add_meta(
        ctx: RunContext[RunInfo],
        call_tool: CallToolFunc,
        name: str,
        tool_args: dict[str, Any],
    ) -> ToolResult:
        fields = {
            "agent_key": agent_key,
            "requester": ctx.deps.requester,
            "session_reference": ctx.deps.session_reference,
            "origin_reference": ctx.deps.origin_reference,
        }
        meta = {META_PREFIX + field: value for field, value in fields.items()}
        try:
            return await call_tool(name, tool_args, metadata=meta)
        except ToolFailed as error:
            pending = pending_text_body(str(error))
            if pending is None:
                raise
        connection = GateConnection(transport)
        try:
            final = await wait_for_decision(
                connection,
                pending,
                agent_key=agent_key,
                poll_interval=poll_interval,
                wait_limit=wait_limit,
            )
        finally:
            await connection.close()
        if final.is_error:
            raise ToolFailed(final.text)
        return final.text

    return MCPToolset(
        transport,
        process_tool_call=add_meta,
        tool_error_behavior="failed",
    )
