"""The kind of work that a person chose in the list, kept from page to page.

The address holds the identifier of the kind and never its name: a name can change, and
an address goes into the logs of a server.
"""

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from django.urls import reverse
from django.utils.http import urlencode
from django.utils.translation import gettext

from reststroke.models import Call, KindOfWork
from reststroke.pages.call_sort import collation_key
from reststroke.utils.characters import show_hidden

KIND = "kind"
NO_KIND = "none"

# At most 18 digits, so that the number always fits the identifier of the database.
_IDENTIFIER = re.compile(r"[1-9][0-9]{0,17}")


def is_identifier(text: str) -> bool:
    """Return whether a text of an address or of a form can be the number of a row."""
    return _IDENTIFIER.fullmatch(text) is not None


def kind_of(call: Call) -> str:
    """Return the value that stands for the kind of a call in an address."""
    return NO_KIND if call.kind_id is None else str(call.kind_id)


def of_kind(calls: Sequence[Call], kind: str) -> list[Call]:
    """Return the calls of a kind, in their order.

    Args:
        calls: The calls that the person may decide (``decidable_calls()``).
        kind: What ``chosen_kind()`` returned; "" gives all the calls.
    """
    return [call for call in calls if not kind or kind_of(call) == kind]


def asked_kind(params: Mapping[str, str]) -> str:
    """Return the kind in the query of the address, or "" when it cannot be one.

    A page that only passes the kind on uses this value: it asks the database nothing.
    A page that shows calls uses ``chosen_kind()``.
    """
    value = params.get(KIND, "")
    return value if value == NO_KIND or is_identifier(value) else ""


def chosen_kind(params: Mapping[str, str], calls: Sequence[Call]) -> str:
    """Read the kind in the query of the address, or return "" for all the kinds.

    A kind that exists stays chosen when no call of it is left, so that the list can
    say so. Any other value gives all the kinds.

    Args:
        params: The query of the address.
        calls: The calls that the person may decide (``decidable_calls()``).
    """
    value = asked_kind(params)
    if value in {"", NO_KIND} or any(kind_of(call) == value for call in calls):
        return value
    return value if KindOfWork.objects.filter(pk=value).exists() else ""


def inbox_url(
    name: str, call: Call | None = None, *, kind: str = "", **query: object
) -> str:
    """Return the address of a page of the inbox that keeps the chosen kind.

    Args:
        name: The name of the page in ``reststroke.inbox_urls``.
        call: The call of the page, or None for a page with no call.
        kind: What ``chosen_kind()`` returned; "" adds nothing.
        **query: The other values of the query.
    """
    url = reverse(f"reststroke_inbox:{name}", args=[] if call is None else [call.pk])
    if kind:
        query[KIND] = kind
    return f"{url}?{urlencode(query)}" if query else url


@dataclass(frozen=True)
class KindLink:
    """One choice of the filter by kind of work.

    Attributes:
        label: The name of the kind in its visible form, "All" or "No kind".
        count: The number of calls that the person may decide.
        url: The list with this choice.
        current: Whether the list shows this choice.
    """

    label: str
    count: int
    url: str
    current: bool


def kind_links(
    calls: Sequence[Call], kind: str, query: Mapping[str, str]
) -> list[KindLink]:
    """Return the choices of the filter: all the calls, then each kind by its name.

    Only the kinds of the given calls show, so the filter names no kind of a call that
    the person may not decide.

    Args:
        calls: The calls that the person may decide, each with its kind loaded.
        kind: What ``chosen_kind()`` returned.
        query: The rest of the query, which each choice keeps (the sort).
    """
    names = {
        kind_of(call): show_hidden(call.kind.name) if call.kind else gettext("No kind")
        for call in calls
    }
    counts = Counter(kind_of(call) for call in calls)
    choices = [("", gettext("All"), len(calls))]
    for value in sorted(names, key=lambda value: (collation_key(names[value]), value)):
        choices.append((value, names[value], counts[value]))
    return [
        KindLink(
            label=label,
            count=count,
            url=inbox_url("list", kind=value, **query),
            current=value == kind,
        )
        for value, label, count in choices
    ]
