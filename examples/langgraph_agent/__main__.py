import argparse
import asyncio
import logging
import secrets

from langgraph_agent.agent import run_agent

logger = logging.getLogger(__name__)


def main() -> None:
    """Run the agent once against a gate and log what each tool answered."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(prog="python -m langgraph_agent")
    parser.add_argument("--gate-url", default="http://127.0.0.1:8100/mcp")
    parser.add_argument("--agent-key", default="demo-agent-key-not-a-secret")
    parser.add_argument("--requester", default="alice@entreprise.example")
    parser.add_argument("--run-id", default=secrets.token_hex(4))
    parser.add_argument("--poll-interval", type=float, default=2.0)
    options = parser.parse_args()
    messages = asyncio.run(
        run_agent(
            options.gate_url,
            agent_key=options.agent_key,
            requester=options.requester,
            run_id=options.run_id,
            poll_interval=options.poll_interval,
        )
    )
    for message in messages:
        if message.type == "tool":
            logger.info("%s: %s", message.name, message.content)


if __name__ == "__main__":
    main()
