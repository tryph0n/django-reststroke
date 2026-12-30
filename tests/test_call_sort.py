"""The sort rules of the table of the calls to decide, on plain rows."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from reststroke.pages.call_sort import (
    BY_KEY,
    SortChoice,
    choice_of,
    collation_key,
    headers_of,
    sort_rows,
)

START = datetime(2026, 1, 1, tzinfo=UTC)


def row(pk, hours=None, action="a/x", flagged=False, requester="alice"):
    """A row that has only what the sort reads; it expires after ``hours``."""
    deadline = None if hours is None else START + timedelta(hours=hours)
    return SimpleNamespace(
        call=SimpleNamespace(pk=pk, deadline=deadline),
        action=action,
        flagged=flagged,
        requester=requester,
    )


def order(rows, key, descending=False):
    choice = SortChoice(BY_KEY[key], descending)
    return [r.call.pk for r in sort_rows(rows, choice)]


@pytest.mark.parametrize(
    ("text", "key"),
    [("Échéances", "echeances"), ("ZOOM", "zoom"), ("Straße", "strasse")],
)
def test_the_collation_key_drops_case_and_accents(text, key):
    assert collation_key(text) == key


@pytest.mark.parametrize("key", ["action", "requester"])
def test_a_text_sorts_with_no_regard_to_case_and_accents(key):
    rows = [
        row(1, **{key: "zoom"}),
        row(2, **{key: "Échéances"}),
        row(3, **{key: "Alpha"}),
        row(4, **{key: "fetch"}),
    ]

    assert order(rows, key) == [3, 2, 4, 1]
    assert order(rows, key, descending=True) == [1, 4, 2, 3]


def test_actions_that_differ_only_by_an_accent_stay_together_in_both_directions():
    rows = [
        row(1, action="Relevé"),
        row(2, action="Relève"),
        row(3, action="Relevé"),
        row(4, action="Relève"),
    ]

    assert order(rows, "action") == [1, 3, 2, 4]
    assert order(rows, "action", descending=True) == [2, 4, 1, 3]


def test_calls_with_equal_values_stay_in_the_order_of_expiry_in_both_directions():
    rows = [
        row(5, hours=9),
        row(4),
        row(3, hours=2),
        row(2, hours=2),
        row(1, hours=1, action="b/x"),
    ]

    assert order(rows, "action") == [2, 3, 5, 4, 1]
    assert order(rows, "action", descending=True) == [1, 2, 3, 5, 4]


def test_the_flags_put_the_calls_with_a_flag_first_and_a_second_click_last():
    rows = [row(1, hours=1), row(2, hours=9, flagged=True), row(3, flagged=True)]

    assert order(rows, "flags") == [2, 3, 1]
    assert order(rows, "flags", descending=True) == [1, 2, 3]


def test_a_call_with_no_deadline_comes_last_in_both_directions():
    rows = [row(4), row(1), row(2, hours=9), row(3, hours=2)]

    assert order(rows, "expires") == [3, 2, 1, 4]
    assert order(rows, "expires", descending=True) == [2, 3, 1, 4]


@pytest.mark.parametrize(
    "query",
    [
        {},
        {"sort": ""},
        {"sort": "nothing", "order": "desc"},
        {"order": "desc"},
    ],
)
def test_an_unknown_or_empty_sort_gives_the_default_order(query):
    choice = choice_of(query)

    assert (choice.column.key, choice.descending) == ("expires", False)


@pytest.mark.parametrize(
    ("query", "key", "descending"),
    [
        ({"sort": "action"}, "action", False),
        ({"sort": "action", "order": "desc"}, "action", True),
        ({"sort": "action", "order": "sideways"}, "action", False),
    ],
)
def test_the_query_chooses_the_column_and_the_direction(query, key, descending):
    choice = choice_of(query)

    assert (choice.column.key, choice.descending) == (key, descending)


def test_only_the_sorted_header_has_a_sort_and_its_link_asks_the_other_direction():
    ascending = headers_of(choice_of({"sort": "action"}), {})
    descending = headers_of(choice_of({"sort": "action", "order": "desc"}), {})

    assert [h.sort for h in ascending if h.sort] == ["ascending"]
    assert ascending[0].url == "?sort=action&order=desc"
    assert ascending[2].url == "?sort=requester"
    assert [h.sort for h in descending if h.sort] == ["descending"]
    assert descending[0].url == "?sort=action"
