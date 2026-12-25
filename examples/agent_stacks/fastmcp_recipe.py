"""Recipe: send a call to the gate with the FastMCP client.

The client sends the fields of the gate in the ``_meta`` of the call. When the
gate says that a person has not decided yet, the helper of the package comes
back with the handle until the answer is final.
"""

import json

from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from reststroke.gate.agent_side import GateConnection, wait_for_decision
from reststroke.gate.names import META_PREFIX


async def call_through_the_gate(
    gate_url: str,
    agent_key: str,
    tool: str,
    arguments: dict,
    *,
    requester: str,
    session_reference: str,
    origin_reference: str,
    poll_interval: float = 2.0,
    wait_limit: float = 600.0,
) -> str:
    """Call ``tool`` through the gate and return the text of the final answer."""
    transport = StreamableHttpTransport(gate_url, auth=agent_key)
    meta = {
        META_PREFIX + name: value
        for name, value in {
            "agent_key": agent_key,
            "requester": requester,
            "session_reference": session_reference,
            "origin_reference": origin_reference,
        }.items()
    }
    async with Client(transport) as client:
        result = await client.call_tool(
            tool, arguments, meta=meta, raise_on_error=False
        )
    text = "".join(block.text for block in result.content if hasattr(block, "text"))
    if result.is_error and json.loads(text).get("answer") == "pending":
        connection = GateConnection(transport)
        try:
            final = await wait_for_decision(
                connection,
                json.loads(text),
                agent_key=agent_key,
                poll_interval=poll_interval,
                wait_limit=wait_limit,
            )
        finally:
            await connection.close()
        return final.text
    return text
