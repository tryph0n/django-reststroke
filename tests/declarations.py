"""A declaration for the test tools that take free arguments."""

OPEN = {
    name: {"type": "any", "required": False}
    for name in ("a", "b", "q", "x", "y", "z", "aa", "big", "filters", "limit")
    + ("mode", "query", "ratio", "invoice", "amount", "reason")
}
