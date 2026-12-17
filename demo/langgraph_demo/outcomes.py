"""Read the outcome of a call in the final answer of the gate, for the log.

Nothing here imports LangGraph or LangChain: it reads the text that the gate
gave, so a program of another framework reads the outcome the same way.
"""

import json


def outcome_of(text: str) -> str:
    """Return ``pending``, ``no`` or ``yes`` for the final answer of a call.

    ``pending`` is a wait that ended with no decision, ``no`` a refusal of the
    gate or of a person, and ``yes`` the text of the tool.
    """
    try:
        body = json.loads(text)
    except ValueError:
        return "yes"
    if isinstance(body, dict) and body.get("answer") in ("pending", "no"):
        return body["answer"]
    return "yes"


def step_line(step: int, tool: str, text: str) -> str:
    """Return the French log line of a step, as the scripted agent writes it."""
    return f"Étape {step}, outil {tool} : {outcome_of(text)}"
