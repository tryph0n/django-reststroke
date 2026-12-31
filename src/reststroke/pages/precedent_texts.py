"""The sentences on precedents, for the page of a call and for the list.

The page and the list say the same facts in two lengths, and the inbox and the
admin share them. The facts come from ``calls/precedents.py``: this module only
words them. A sentence never says "new" or "first time", because an older call
can be emptied, purged or closed to the reader.
"""

from django.utils import formats, timezone
from django.utils.translation import gettext

from reststroke.calls.argument_text import argument_text
from reststroke.calls.precedents import AcceptedTarget
from reststroke.models import Call
from reststroke.pages.long_values import short_text
from reststroke.pages.text_parts import Part, parts_of
from reststroke.utils.characters import show_hidden


def no_precedent_parts(argument: str, nothing_to_compare: bool) -> list[Part]:
    """Return the sentence of the page for a value that no accepted call had.

    Args:
        argument: The name of the main argument, as the call has it.
        nothing_to_compare: Whether the reader may decide no accepted call of the
            tool at all, so that the value is compared with nothing.
    """
    sentence = (
        gettext(
            "Among the calls that you may decide and that still have their "
            "content, no call of this tool was accepted before this call "
            "arrived: %(arg)s is compared with nothing."
        )
        if nothing_to_compare
        else gettext(
            "Among the calls that you may decide and that still have their "
            "content, none accepted before this call arrived had this value "
            "of %(arg)s."
        )
    )
    return parts_of(sentence, {"arg": show_hidden(argument)})


def no_main_argument_text() -> str:
    """Return the sentence of the page for a marked tool with no main argument."""
    return gettext(
        "No main argument is chosen for this tool: reststroke compares nothing."
    )


def accepted_parts(call: Call, found: AcceptedTarget, url: str) -> list[Part]:
    """Return the sentence of the page for a record that an accepted call named.

    Args:
        call: The waiting call.
        found: The newest accepted call on the same record.
        url: The page of the accepted call, or "" for no link.
    """
    moment = timezone.localtime(found.accepted_at)
    return parts_of(
        gettext("Already accepted with this tool on %(record)s: call %(n)s, %(date)s."),
        {
            "record": record_text(call, found.argument),
            "n": [Part(str(found.call_id), False, url)],
            "date": formats.date_format(moment, "DATE_FORMAT"),
        },
    )


def listed_no_precedent_parts(argument: str) -> list[Part]:
    """Return the sentence of the list for a value with no precedent."""
    return parts_of(
        gettext("No visible precedent for %(arg)s on arrival"),
        {"arg": show_hidden(argument)},
    )


def listed_accepted_parts(call: Call, found: AcceptedTarget) -> list[Part]:
    """Return the sentence of the list for a record that an accepted call named."""
    return parts_of(
        gettext("Already accepted on %(record)s"),
        {"record": record_text(call, found.argument)},
    )


def record_text(call: Call, argument: str) -> str:
    """Return the value of an argument that names a record, as a list shows it."""
    return short_text(argument_text(call.arguments[argument]))[0]
