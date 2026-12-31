"""How a page writes the value of an argument, and the order of the arguments."""

import json

from reststroke.models import Call


def argument_text(value: object) -> str:
    """Return one argument value as text, its hidden characters not yet shown.

    A string is the text itself and an empty string is ``""``. Any other value
    is compact JSON, so the number 12 and the text "12" are two values.
    """
    if value == "":
        return '""'
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def names_in_order(arguments: dict | None, main_argument: str) -> list[str]:
    """Return the names of the arguments, the main one first, the others sorted."""
    return sorted(arguments or (), key=lambda name: (name != main_argument, name))


def main_argument_of(call: Call) -> str:
    """Return the name of the main argument of the tool of the call, or ""."""
    return call.tool.main_argument_in_force if call.tool else ""
