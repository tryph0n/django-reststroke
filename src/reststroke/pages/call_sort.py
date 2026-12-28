"""The sort of the table of the calls to decide, chosen in the address."""

import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from django.utils.http import urlencode
from django.utils.translation import gettext_lazy as _

if TYPE_CHECKING:
    from reststroke.pages.inbox import ListedCall

DEFAULT_KEY = "arrived"


def collation_key(text: str) -> str:
    """Return the text without case and accents, so "Échéances" sorts as "echeances".

    Args:
        text: A text as the page shows it.
    """
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


@dataclass(frozen=True)
class SortColumn:
    """One column of the table that a person can sort.

    Attributes:
        key: The value of ``sort`` in the address.
        label: The text of the header.
        value: The value to sort by, or None for a call that has no value.
        none_at: Where the calls with no value go, in both directions.
    """

    key: str
    label: str
    value: Callable[["ListedCall"], object]
    none_at: Literal["first", "last"] = "last"


COLUMNS = (
    SortColumn("number", _("number"), lambda row: row.call.pk),
    SortColumn("tool", _("tool / Request"), lambda row: collation_key(row.tool)),
    SortColumn(
        "kind",
        _("kind of work"),
        lambda row: (collation_key(row.kind), row.kind) if row.call.kind_id else None,
        none_at="first",
    ),
    SortColumn("agent", _("agent"), lambda row: collation_key(row.agent)),
    SortColumn("requester", _("requester"), lambda row: collation_key(row.requester)),
    SortColumn(DEFAULT_KEY, _("arrived at"), lambda row: row.call.created_at),
    SortColumn("deadline", _("deadline"), lambda row: row.call.deadline),
)
BY_KEY = {column.key: column for column in COLUMNS}


@dataclass(frozen=True)
class SortChoice:
    """The column and the direction that the address asks for.

    Attributes:
        column: The column to sort by.
        descending: Whether the order is reversed.
    """

    column: SortColumn
    descending: bool


def choice_of(params: Mapping[str, str]) -> SortChoice:
    """Read the sort from the query of the address; an unknown value gives the default.

    Args:
        params: The query of the address, with ``sort`` and ``order``.
    """
    column = BY_KEY.get(params.get("sort", ""))
    if column is None:
        return SortChoice(BY_KEY[DEFAULT_KEY], descending=False)
    return SortChoice(column, descending=params.get("order") == "desc")


def sort_rows(rows: list["ListedCall"], choice: SortChoice) -> list["ListedCall"]:
    """Sort the rows; calls with equal values stay oldest first in both directions.

    A call with no value goes where the column says, in both directions. The
    sort is stable and ``reverse`` keeps the order of equal values, so the
    finished list is not reversed after the sort.

    Args:
        rows: The rows, in any order.
        choice: The column and the direction.
    """
    oldest_first = sorted(rows, key=lambda row: (row.call.created_at, row.call.pk))
    value = choice.column.value
    with_value = [row for row in oldest_first if value(row) is not None]
    without = [row for row in oldest_first if value(row) is None]
    with_value.sort(key=value, reverse=choice.descending)
    if choice.column.none_at == "first":
        return without + with_value
    return with_value + without


@dataclass(frozen=True)
class SortHeader:
    """One header of the table.

    Attributes:
        label: The text of the header.
        url: The address that sorts by this column.
        sort: The value of ``aria-sort`` ("ascending" or "descending") for the
            sorted column, else "".
        arrow: The arrow that shows the state, for the eye only.
    """

    label: str
    url: str
    sort: str
    arrow: str


def headers_of(choice: SortChoice) -> list[SortHeader]:
    """Return the headers of the table, one for each sortable column.

    A click on the sorted column asks the other direction; a click on another
    column asks its first direction.

    Args:
        choice: The column and the direction now.
    """
    headers = []
    for column in COLUMNS:
        sorted_now = column is choice.column
        if sorted_now and not choice.descending:
            query = {"sort": column.key, "order": "desc"}
        else:
            query = {"sort": column.key}
        direction = "descending" if choice.descending else "ascending"
        headers.append(
            SortHeader(
                label=str(column.label),
                url="?" + urlencode(query),
                sort=direction if sorted_now else "",
                arrow=("↓" if choice.descending else "↑") if sorted_now else "↕",
            )
        )
    return headers
