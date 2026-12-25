"""Recipe: connect the OpenAI Agents SDK to the gate.

The server object sends the agent key as bearer token, and a
``tool_meta_resolver`` puts the fields of the gate in the ``_meta`` of each
call, also of the come-back tool ``reststroke-answer``, which needs only the
agent key.
"""

from dataclasses import dataclass

from agents.mcp import MCPServerStreamableHttp, MCPToolMetaContext

from reststroke.gate.names import ANSWER_TOOL, META_PREFIX

CLOSE_WAIT = 5.0


@dataclass(frozen=True)
class RunInfo:
    """What the program knows about the run; the run context carries it."""

    requester: str
    session_reference: str
    origin_reference: str


def read_timeout(time_limit: float, tool_time_limit: float) -> float:
    """Return a read time, in seconds, above what one answer of the gate waits.

    On ``yes``, one answer waits for four requests to reststroke, each up to
    ``time_limit``, and for the call to the tool server, up to
    ``tool_time_limit`` and then up to ``CLOSE_WAIT`` seconds to close. The SDK
    lists the tools at each turn, so the gate already has the called tool and
    lists nothing before the call. The SDK default of 5 seconds ends a slower
    answer as a timeout for the agent.
    """
    return 4 * time_limit + tool_time_limit + CLOSE_WAIT + 1


def build_gate_server(
    gate_url: str,
    agent_key: str,
    *,
    time_limit: float = 5.0,
    tool_time_limit: float = 60.0,
) -> MCPServerStreamableHttp:
    """Return the MCP server of the gate, for ``Agent(mcp_servers=[...])``.

    The run gets a ``RunInfo`` as its context (``Runner.run(..., context=...)``).
    ``time_limit`` and ``tool_time_limit`` are those of the gate.
    """

    def resolve_meta(context: MCPToolMetaContext) -> dict[str, str]:
        fields = {"agent_key": agent_key}
        if context.tool_name != ANSWER_TOOL:
            info = context.run_context.context
            fields.update(
                requester=info.requester,
                session_reference=info.session_reference,
                origin_reference=info.origin_reference,
            )
        return {META_PREFIX + name: value for name, value in fields.items()}

    return MCPServerStreamableHttp(
        name="gate",
        params={"url": gate_url, "headers": {"Authorization": f"Bearer {agent_key}"}},
        client_session_timeout_seconds=read_timeout(time_limit, tool_time_limit),
        tool_meta_resolver=resolve_meta,
    )
