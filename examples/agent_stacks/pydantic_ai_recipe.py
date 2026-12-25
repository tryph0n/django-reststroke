"""Recipe: connect Pydantic AI to the gate.

The toolset sends the agent key as bearer token, and a ``process_tool_call``
hook puts the fields of the gate in the ``_meta`` of each call, also of the
come-back tool ``reststroke-answer``, which needs only the agent key.
"""

from dataclasses import dataclass
from typing import Any

from pydantic_ai import RunContext
from pydantic_ai.mcp import MCPToolset

from reststroke.gate.names import ANSWER_TOOL, META_PREFIX


@dataclass(frozen=True)
class RunInfo:
    """What the program knows about the run; the run dependencies carry it."""

    requester: str
    session_reference: str
    origin_reference: str


def build_gate_toolset(gate_url: str, agent_key: str) -> MCPToolset:
    """Return the toolset of the gate, for ``Agent(toolsets=[...])``.

    The run gets a ``RunInfo`` as its ``deps``. The gate gives ``no`` and
    ``pending`` as tool errors: with the default ``'retry'`` the model would get
    a waiting call as an error to correct, so ``'failed'`` records it as a
    failed result that the model reads, and the model comes back with the handle.
    """

    async def add_meta(
        ctx: RunContext[RunInfo], call_tool: Any, name: str, tool_args: dict[str, Any]
    ) -> Any:
        fields = {"agent_key": agent_key}
        if name != ANSWER_TOOL:
            fields.update(
                requester=ctx.deps.requester,
                session_reference=ctx.deps.session_reference,
                origin_reference=ctx.deps.origin_reference,
            )
        meta = {META_PREFIX + field: value for field, value in fields.items()}
        return await call_tool(name, tool_args, metadata=meta)

    return MCPToolset(
        gate_url,
        auth=agent_key,
        process_tool_call=add_meta,
        tool_error_behavior="failed",
    )
