"""What the two demo programs share: the outcome of a call, and their log lines.

The outcome is read in the final answer of the gate, for the log.

Nothing here imports LangGraph or LangChain, also through another module: it
reads the answer that the gate gave (``GateAnswer`` of
``reststroke.gate.agent_side``, which needs only FastMCP), so a program of
another framework reads the outcome the same way.
"""

import json
import logging

from demo_language import pgettext

from reststroke.gate.agent_side import GateAnswer

AGENT_DISABLED = "agent_disabled"

# How long each demo program waits for a person to decide, in seconds: a reader
# of the long scenes can take more than ten minutes, and the agent has then gone
# on. A wait sends no request to a model, so it costs nothing in the real mode.
# The default of the package is shorter, because a host is not a reader.
WAIT_LIMIT = 3600.0

# The longest reason that the log keeps: a tool that fails can answer any text.
MAX_REASON_LENGTH = 200


def stopped() -> str:
    """Return the log line of a run that a person stopped."""
    return pgettext(
        "log line",
        "Agent stopped by a person: the gate refuses its calls, so the program stops.",
    )


def no_answer() -> str:
    """Return the log line of a gate that does not answer."""
    return pgettext(
        "log line",
        "The gate does not answer: the agent stops without sending the request again, "
        "because the gate may have received it and a second send would be a new call.",
    )


def gate_refusal() -> str:
    """Return the log line of an HTTP request that the gate refused."""
    return pgettext(
        "log line",
        "Gate refusal: it refused the HTTP request (agent stopped or disabled, "
        "unknown agent key, or reststroke not answering), so the program stops.",
    )


def quiet_http_clients() -> None:
    """Keep the log of the HTTP clients out of the demo log."""
    for name in ("httpx", "httpx2", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)


class AgentStopped(Exception):
    """The gate refused a call because a person stopped the agent."""


def _body(text: str) -> dict:
    try:
        body = json.loads(text)
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def outcome_of(answer: GateAnswer) -> str:
    """Return ``yes``, ``pending``, ``no`` or ``error`` for the answer of a call.

    ``yes`` is a result of the tool, ``pending`` a wait that ended with no
    decision, ``no`` a refusal of the gate or of a person, and ``error`` a tool
    that failed after the gate let the call pass.
    """
    if not answer.is_error:
        return "yes"
    kind = _body(answer.text).get("answer")
    return kind if kind in ("pending", "no") else "error"


def refusal_reason(answer: GateAnswer) -> str:
    """Return the reason of a refusal, on one line and short, or an empty text."""
    body = _body(answer.text)
    reason = " ".join(str(body.get("reason") or body.get("error") or "").split())
    return reason[:MAX_REASON_LENGTH]


def is_stop(answer: GateAnswer) -> bool:
    """Tell a call refused because a person stopped the agent."""
    return (
        outcome_of(answer) == "no"
        and _body(answer.text).get("reason") == AGENT_DISABLED
    )


def step_text(step: int, tool: str, outcome: str) -> str:
    """Return the log line of a step: its number, its tool and its outcome."""
    return pgettext("log line", "Step %(step)d, tool %(tool)s: %(outcome)s") % {
        "step": step,
        "tool": tool,
        "outcome": outcome,
    }


def with_reason(line: str, reason: str) -> str:
    """Return ``line`` followed by the reason of a refusal or of an error."""
    return line + pgettext("log line", ", reason: %(reason)s") % {"reason": reason}


def step_line(step: int, tool: str, answer: GateAnswer) -> str:
    """Return the log line of a step, as the LangGraph agents write it.

    A result after a wait says that a person accepted the call, and a refusal
    gives its reason.
    """
    outcome = outcome_of(answer)
    line = step_text(step, tool, outcome)
    if outcome == "yes" and answer.waited:
        return line + pgettext("log line", ", after a person accepted it")
    if outcome == "no" and (reason := refusal_reason(answer)):
        return with_reason(line, reason)
    return line
