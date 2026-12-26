import argparse
import asyncio
import itertools
import logging
import os
import secrets
import sys

from gate_outcomes import (
    GATE_REFUSAL,
    NO_ANSWER,
    STOPPED,
    WAIT_LIMIT,
    AgentStopped,
    is_stop,
    quiet_http_clients,
    step_line,
)
from langgraph_agent.agent import run_agent
from mcp.shared.exceptions import MCPError

from langgraph_demo.models import explain_error, model_for
from langgraph_demo.profiles import PROFILES
from langgraph_demo.providers import ModelUnavailable
from reststroke.gate.agent_side import (
    GateAnswer,
    is_lost,
    poll_interval_value,
    wait_limit_value,
)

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
    parser.add_argument("--wait-limit", type=wait_limit_value, default=WAIT_LIMIT)
    return parser


def log_answer(step: int, tool: str, answer: GateAnswer) -> None:
    """Log the line of a step; raise ``AgentStopped`` when a person stopped the agent."""
    logger.info(step_line(step, tool, answer))
    if is_stop(answer):
        raise AgentStopped


async def run_and_log(gate, options: argparse.Namespace) -> bool:
    """Run the agent of ``options`` once and log each step, then the end of the run.

    Return False when the model ended the run (a wrong setting, a missing or
    refused key, a spend limit, a provider out of reach) or when the gate cannot
    be reached (``NO_ANSWER``), after one French log line and no traceback; True
    otherwise.

    A stop of the agent by a person ends the run with one French log line and no
    traceback. The answer of a call says it (``agent_disabled``), or the gate
    refuses the HTTP request of the stopped agent: the client then gets an
    ``MCPError`` with no body, so the line names the possible causes.
    """
    profile = PROFILES[options.agent]
    environ = dict(os.environ)
    steps = itertools.count(1)
    try:
        model = model_for(profile, environ)
        await run_agent(
            gate,
            agent_key=profile.key,
            requester=options.requester or profile.requester,
            run_id=options.run_id,
            request=profile.request,
            model=model,
            poll_interval=options.poll_interval,
            wait_limit=options.wait_limit,
            on_answer=lambda tool, answer: log_answer(next(steps), tool, answer),
        )
    except AgentStopped:
        logger.info(STOPPED)
    except MCPError as error:
        if not is_lost(error):
            logger.info(GATE_REFUSAL)
            return True
        logger.info(NO_ANSWER)
        return False
    except ModelUnavailable as error:
        logger.error("%s", error)
        return False
    except Exception as error:
        if is_lost(error):
            logger.info(NO_ANSWER)
            return False
        line = explain_error(error, environ)
        if line is None:
            raise
        logger.error("%s", line)
        return False
    return True


def main() -> None:
    """Run one demo agent once against the gate and log the outcome of each step."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    quiet_http_clients()
    options = build_parser().parse_args()
    if not asyncio.run(run_and_log(options.gate_url, options)):
        sys.exit(1)


if __name__ == "__main__":
    main()
