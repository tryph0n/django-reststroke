import argparse
import asyncio
import logging
import secrets
from pathlib import Path

from langgraph_agent.agent import run_agent
from reststroke.gate.agent_side import poll_interval_value, wait_limit_value

logger = logging.getLogger(__name__)


def main() -> None:
    """Run the agent once against a gate and log what each tool answered."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(prog="python -m langgraph_agent")
    parser.add_argument("--gate-url", default="http://127.0.0.1:8100/mcp")
    # A file, because any user of the host can read a command line.
    parser.add_argument("--agent-key-file", type=Path, required=True)
    parser.add_argument("--requester", required=True)
    parser.add_argument("--run-id", default=secrets.token_hex(4))
    parser.add_argument("--poll-interval", type=poll_interval_value, default=2.0)
    parser.add_argument("--wait-limit", type=wait_limit_value, default=600.0)
    options = parser.parse_args()
    messages = asyncio.run(
        run_agent(
            options.gate_url,
            agent_key=options.agent_key_file.read_text().strip(),
            requester=options.requester,
            run_id=options.run_id,
            poll_interval=options.poll_interval,
            wait_limit=options.wait_limit,
        )
    )
    for message in messages:
        if message.type == "tool":
            logger.info("%s: %s", message.name, message.content)


if __name__ == "__main__":
    main()
