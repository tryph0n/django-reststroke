"""An agent program that sends one call through the gate and prints the answer.

It sends the call with the helper of the package, waits while a person decides
it in the inbox, and prints the final answer. No model is involved: the program
makes the call itself, the way an agent framework does for a call of its model.
"""

import argparse
import asyncio
import secrets
from pathlib import Path

from fastmcp.client.transports import StreamableHttpTransport

from reststroke.gate.agent_side import GateConnection, send_call


async def run(gate_url: str, agent_key: str, requester: str, line: str) -> str:
    """Send the call and return the text of the final answer."""
    connection = GateConnection(StreamableHttpTransport(gate_url, auth=agent_key))
    run_id = secrets.token_hex(4)
    try:
        answer = await send_call(
            connection,
            "notes_append_line",
            {"line": line},
            agent_key=agent_key,
            requester=requester,
            session_reference=f"minimal-{run_id}",
            origin_reference=f"minimal-{run_id}-1",
            justification="The example adds one line to the notes.",
        )
    finally:
        await connection.close()
    return answer.text


def main() -> None:
    """Run the agent once."""
    parser = argparse.ArgumentParser(prog="python agent.py")
    parser.add_argument("--gate-url", default="http://127.0.0.1:8100/mcp")
    # A file, because any user of the machine can read a command line.
    parser.add_argument("--agent-key-file", type=Path, default=Path("agent.key"))
    parser.add_argument("--requester", required=True)
    parser.add_argument("--line", default="Hello from the agent")
    options = parser.parse_args()
    print(
        asyncio.run(
            run(
                options.gate_url,
                options.agent_key_file.read_text().strip(),
                options.requester,
                options.line,
            )
        )
    )


if __name__ == "__main__":
    main()
