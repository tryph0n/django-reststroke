import io
import tokenize
from collections.abc import Iterator


def string_parts(source: str) -> Iterator[tuple[int, str]]:
    """Gives the line and the text of each string, and each piece of an f-string.

    The line is the one where the string starts, or where the piece starts.
    """
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type in {tokenize.STRING, tokenize.FSTRING_MIDDLE}:
            yield token.start[0], token.string
