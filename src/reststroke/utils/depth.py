"""The depth of nesting of a value.

Three steps read the arguments of a call with recursion: the parse of the JSON
body, the canonical form of the fingerprint and the JSON text of the admin page.
The limit of Python is 1000 frames, and the server stack uses some of them, so
``MAX_DEPTH`` is far below it. The check itself uses a stack, so it works on the
input that breaks recursion.
"""

# The deepest nesting of containers that a call may have: the arguments are
# level 1, so ``{"a": [1]}`` is 2.
MAX_DEPTH = 100


def is_too_deep(value: object, limit: int = MAX_DEPTH) -> bool:
    """Return True when mappings and lists nest more than ``limit`` levels deep."""
    stack = [(value, 1)]
    while stack:
        current, depth = stack.pop()
        if isinstance(current, dict):
            children = current.values()
        elif isinstance(current, list | tuple):
            children = current
        else:
            continue
        if depth > limit:
            return True
        stack.extend((child, depth + 1) for child in children)
    return False
