"""Fingerprint of a call, computed from a canonical form of what the person sees."""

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
            return int(value)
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
    envelope = {
        "arguments": _canonical(arguments),
        "deadline": _canonical(deadline),
        "evidence": evidence,
        "justification": justification,
        "message": message,
        "requester": requester,
        "server": server,
        "tool": tool,
    }
    text = json.dumps(
        envelope,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )
    return hashlib.sha256(text.encode("ascii")).hexdigest()
