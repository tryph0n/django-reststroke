"""A JSON reader that refuses the numbers that RFC 8259 does not allow."""

import json
import math


def _refuse_constant(text: str) -> object:
    raise ValueError(f"JSON does not allow {text}")


def _parse_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(f"JSON number out of range: {text}")
    return value


def loads(data: bytes) -> object:
    """Parse JSON bytes, refusing ``NaN``, ``Infinity`` and a number out of range.

    ``json.JSONDecodeError`` and ``UnicodeDecodeError`` pass through: both are
    ``ValueError``. A body nested too deep for the parser raises ``ValueError``
    too, in place of ``RecursionError``.
    """
    try:
        return json.loads(
            data, parse_constant=_refuse_constant, parse_float=_parse_float
        )
    except RecursionError:
        raise ValueError("JSON nested too deep") from None
