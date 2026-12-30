"""The order of the calls to decide, and the sort that a person chooses in the address."""

import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from django.utils.http import urlencode
from django.utils.translation import gettext_lazy as _

from reststroke.models import Call

if TYPE_CHECKING:
    from reststroke.pages.call_rows import ListedCall

DEFAULT_KEY = "expires"


def expiry_order(call: Call) -> tuple[bool, datetime | None, int]:
    """Return the key that puts first the call that expires first.

    The lowest number comes first among calls with one deadline, and a call with no
    deadline comes last. The list and the next call after a decision both use it, so
    that they agree.

    Args:
        call: The call.
    """
    return (call.deadline is None, call.deadline, call.pk)


def most_urgent(calls: Iterable[Call]) -> Call | None:
    """Return the first of the calls whose deadline has not passed, or None.

    A call whose deadline has passed can only be refused, so it is not urgent.

    Args:
        calls: The calls, in any order.
    """
    return min(
        (call for call in calls if not call.deadline_passed()),
        key=expiry_order,
        default=None,
    )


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
        value: The value to sort by, or None for a call that has no value: it goes
            last, in both directions.
    """

    key: str
    label: str
    value: Callable[["ListedCall"], object]


COLUMNS = (
    SortColumn(
        "action", _("Action"), lambda row: (collation_key(row.action), row.action)
    ),
    SortColumn("flags", _("Flags"), lambda row: not row.flagged),
    SortColumn("requester", _("Requester"), lambda row: collation_key(row.requester)),
    SortColumn(DEFAULT_KEY, _("Expires"), lambda row: row.call.deadline),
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

    @property
    def query(self) -> dict[str, str]:
        """The query that asks for this choice, empty for the default one."""
        if self.descending:
            return {"sort": self.column.key, "order": "desc"}
        return {} if self.column.key == DEFAULT_KEY else {"sort": self.column.key}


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
    """Sort the rows; calls with equal values keep ``expiry_order()`` in both directions.

    The sort is stable and ``reverse`` keeps the order of equal values, so the
    finished list is not reversed after the sort.

    Args:
        rows: The rows, in any order.
        choice: The column and the direction.
    """
    in_order = sorted(rows, key=lambda row: expiry_order(row.call))
    value = choice.column.value
    with_value = [row for row in in_order if value(row) is not None]
    with_value.sort(key=value, reverse=choice.descending)
    return with_value + [row for row in in_order if value(row) is None]


@dataclass(frozen=True)
class SortHeader:
    """One header of the table.

    Attributes:
        key: The key of the column.
        label: The text of the header.
        url: The address that sorts by this column.
        sort: The value of ``aria-sort`` ("ascending" or "descending") for the
            sorted column, else "".
    """

    key: str
    label: str
    url: str
    sort: str


def headers_of(choice: SortChoice, kept: Mapping[str, str]) -> list[SortHeader]:
    """Return the headers of the table, one for each sortable column.

    A click on the sorted column asks the other direction; a click on another
    column asks its first direction.

    Args:
        choice: The column and the direction now.
        kept: The rest of the query, which each header keeps (the kind of work).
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
                key=column.key,
                label=str(column.label),
                url="?" + urlencode({**query, **kept}),
                sort=direction if sorted_now else "",
            )
        )
    return headers
