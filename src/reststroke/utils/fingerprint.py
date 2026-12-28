"""Fingerprints of a call, of a tool and of a rule text, from a canonical form of what a person reads."""

import hashlib
import json
import math
from datetime import UTC, datetime
from decimal import Decimal


def _canonical(value: object) -> object:
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("A fingerprint cannot hold a NaN or an infinite float")
        if value.is_integer():
            # The integer of the decimal text of the float, which is what
            # PostgreSQL stores: int(1e23) would give a different number.
            return int(Decimal(repr(value)))
        return value
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("A fingerprint cannot hold a NaN or an infinite decimal")
        return str(value)
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("A fingerprint cannot hold a naive datetime")
        return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError(
                    f"A fingerprint needs str keys, got {type(key).__name__}"
                )
            result[key] = _canonical(item)
        return result
    if isinstance(value, list | tuple):
        return [_canonical(item) for item in value]
    raise TypeError(f"A fingerprint cannot hold a {type(value).__name__}")


def compute_fingerprint(
    *,
    tool: str,
    server: str,
    arguments: object,
    requester: str,
    message: str,
    justification: str,
    evidence: str,
    deadline: datetime | None,
) -> str:
    """Return the SHA-256 hex digest of the canonical form of a call."""
    return _digest(
        {
            "arguments": _canonical(arguments),
            "deadline": _canonical(deadline),
            "evidence": evidence,
            "justification": justification,
            "message": message,
            "requester": requester,
            "server": server,
            "tool": tool,
        }
    )


def tool_fingerprint(
    *, server: str, name: str, declaration: object, definition: object
) -> str:
    """Return the SHA-256 hex digest of the canonical form of a tool.

    Args:
        server: The server of the tool.
        name: The name of the tool on its server.
        declaration: The declared arguments of the tool (``Tool.arguments``).
        definition: The definition that the tool server serves, as the gate
            reported it (``Tool.definition``).

    Returns:
        64 hexadecimal digits that change when any of the four values changes.
    """
    return _digest(
        {
            "declaration": _canonical(declaration),
            "definition": _canonical(definition),
            "name": name,
            "server": server,
        }
    )


def rule_text_fingerprint(values: dict[str, object]) -> str:
    """Return the SHA-256 hex digest of the canonical form of a rule text.

    Args:
        values: The value of each field of the text, by name. The caller turns a
            value that ``_canonical()`` cannot hold (a date, a decimal, a model
            object) into a str or an int first, so that one text gives one
            fingerprint. A value of another type raises ``TypeError``: a field
            is never left out.

    Returns:
        64 hexadecimal digits that change when any value changes.
    """
    return _digest({"text": _canonical(values)})


def canonical_digest(envelope: dict[str, object]) -> bytes:
    """Return the 32 bytes of the SHA-256 of the canonical JSON of ``envelope``.

    The gate uses it for the digests of its handle, so that one canonical form
    serves the fingerprint and the handle.

    Args:
        envelope: A dict with str keys; each value is canonicalized first.

    Returns:
        The raw SHA-256 digest.
    """
    return bytes.fromhex(_digest(_canonical(envelope)))


def _digest(envelope: dict[str, object]) -> str:
    text = json.dumps(
        envelope,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )
    return hashlib.sha256(text.encode("ascii")).hexdigest()
