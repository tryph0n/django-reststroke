"""A decimal number as plain digits."""

from decimal import Decimal


def plain_decimal(value: Decimal) -> str:
    """Return ``value`` as plain digits, with no zero at the end of the decimals.

    ``Decimal.normalize()`` is no fix: it rounds at 28 digits, and a bound of a
    rule holds 30, so two different bounds could give one text.

    Args:
        value: A finite decimal number.

    Returns:
        The digits with no exponent: ``100.0000000000`` and ``100`` give
        ``"100"``, and ``0E-10`` and ``-0`` give ``"0"``.
    """
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text
