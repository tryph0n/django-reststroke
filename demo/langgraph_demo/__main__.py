import argparse
import asyncio
import itertools
import logging
import secrets

from langgraph_agent.agent import run_agent
from langgraph_agent.gate_calls import poll_interval_value, wait_limit_value

from langgraph_demo.models import model_for
from langgraph_demo.outcomes import step_line
from langgraph_demo.profiles import PROFILES

logger = logging.getLogger(__name__)

# The longest requester that the demo tools accept, and the longest run id: the
# session reference "langgraph-<run id>" and the origin reference of a call
# stay under the 255 characters of reststroke.
MAX_REQUESTER_LENGTH = 254
MAX_RUN_ID_LENGTH = 64


def _text(name: str, limit: int):
    def parse(text: str) -> str:
        if not 0 < len(text) <= limit:
            raise argparse.ArgumentTypeError(
                f"{name} must have 1 to {limit} characters, not {len(text)}"
            )
        return text

    return parse


def build_parser() -> argparse.ArgumentParser:
    """Return the parser of the command line."""
    parser = argparse.ArgumentParser(prog="python -m langgraph_demo")
    parser.add_argument("--agent", choices=sorted(PROFILES), required=True)
    parser.add_argument("--gate-url", default="http://gate:8100/mcp")
    parser.add_argument(
        "--requester",
        type=_text("the requester", MAX_REQUESTER_LENGTH),
        help="the person for whom the agent acts; the default is the one of the agent",
    )
    parser.add_argument(
        "--run-id",
        type=_text("the run id", MAX_RUN_ID_LENGTH),
        default=secrets.token_hex(4),
    )
    parser.add_argument("--poll-interval", type=poll_interval_value, default=2.0)
    parser.add_argument("--wait-limit", type=wait_limit_value, default=600.0)
    return parser


def main() -> None:
    """Run one demo agent once against the gate and log the outcome of each step."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    options = build_parser().parse_args()
    profile = PROFILES[options.agent]
    steps = itertools.count(1)
    asyncio.run(
        run_agent(
            options.gate_url,
            agent_key=profile.key,
            requester=options.requester or profile.requester,
            run_id=options.run_id,
            request=profile.request,
            model=model_for(profile),
            poll_interval=options.poll_interval,
            wait_limit=options.wait_limit,
            on_answer=lambda tool, text: logger.info(
                step_line(next(steps), tool, text)
            ),
        )
    )


if __name__ == "__main__":
    main()
