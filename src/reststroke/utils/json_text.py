"""The JSON text of an argument of a call, in a query."""

from django.db.models import Expression, F, Func, JSONField, TextField, Value
from django.db.models.functions import Cast


def argument_json_text(argument: str) -> Expression:
    """Return the JSON text of an argument of a call, NULL when the call has none.

    The JSON text keeps the number 1 and the text "1" apart, as the rules do. It
    is never empty for a value, and has no raw line break: JSON escapes them.

    Args:
        argument: The name of the argument, for a query of calls.
    """
    # Not a key transform of Django: it reads a name of digits as an index.
    found = Func(
        F("arguments"),
        Value(argument, TextField()),
        function="jsonb_extract_path",
        output_field=JSONField(),
    )
    return Cast(found, TextField())
