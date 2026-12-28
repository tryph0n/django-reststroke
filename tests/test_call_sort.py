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


def row(
    pk, age=0, tool="a/x", kind=None, deadline=None, agent="agent", requester="alice"
):
    """A row that has only what the sort reads; a larger ``age`` arrived earlier."""
    call = SimpleNamespace(
        pk=pk,
        created_at=START - timedelta(minutes=age),
        deadline=deadline,
        kind_id=1 if kind else None,
    )
    return SimpleNamespace(
        call=call,
        tool=tool,
        kind=kind or "No kind",
        agent=agent,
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


def test_an_accented_name_sorts_among_its_base_letters_not_after_z():
    rows = [row(1, tool="Zoom"), row(2, tool="Échéances"), row(3, tool="alpha")]

    assert order(rows, "tool") == [3, 2, 1]
    assert order(rows, "tool", descending=True) == [1, 2, 3]


def test_calls_with_equal_values_stay_oldest_first_in_both_directions():
    rows = [row(1, age=1), row(2, age=5), row(3, age=3, tool="b/x")]

    assert order(rows, "tool") == [2, 1, 3]
    assert order(rows, "tool", descending=True) == [3, 2, 1]


def test_the_default_is_the_oldest_call_first_and_a_second_click_reverses_it():
    rows = [row(1, age=1), row(2, age=9), row(3, age=5)]

    assert order(rows, "arrived") == [2, 3, 1]
    assert order(rows, "arrived", descending=True) == [1, 3, 2]


def test_a_call_with_no_deadline_comes_last_in_both_directions():
    rows = [
        row(1),
        row(2, deadline=START + timedelta(hours=9)),
        row(3, deadline=START + timedelta(hours=2)),
        row(4, age=3),
    ]

    assert order(rows, "deadline") == [3, 2, 4, 1]
    assert order(rows, "deadline", descending=True) == [2, 3, 4, 1]


def test_a_call_with_no_kind_comes_first_in_both_directions():
    rows = [row(1, kind="Pay"), row(2), row(3, kind="fetch"), row(4, age=3)]

    assert order(rows, "kind") == [4, 2, 3, 1]
    assert order(rows, "kind", descending=True) == [4, 2, 1, 3]


def test_kinds_that_differ_only_by_an_accent_stay_together_in_both_directions():
    rows = [
        row(1, kind="Relevé"),
        row(2, kind="Relève"),
        row(3, kind="Relevé"),
        row(4, kind="Relève"),
    ]

    assert order(rows, "kind") == [1, 3, 2, 4]
    assert order(rows, "kind", descending=True) == [2, 4, 1, 3]


@pytest.mark.parametrize("key", ["agent", "requester"])
def test_the_agent_and_the_requester_sort_by_text_ignoring_case(key):
    rows = [
        row(1, **{key: "zoe"}),
        row(2, **{key: "Alice"}),
        row(3, **{key: "bob"}),
    ]

    assert order(rows, key) == [2, 3, 1]
    assert order(rows, key, descending=True) == [1, 3, 2]


def test_the_number_sorts_as_a_number_not_as_text():
    rows = [row(10), row(9), row(100)]

    assert order(rows, "number") == [9, 10, 100]


@pytest.mark.parametrize(
    "query",
    [
        {},
        {"sort": ""},
        {"sort": "nothing", "order": "desc"},
        {"sort": "mark"},
        {"order": "desc"},
    ],
)
def test_an_unknown_or_empty_sort_gives_the_default_order(query):
    choice = choice_of(query)

    assert (choice.column.key, choice.descending) == ("arrived", False)


@pytest.mark.parametrize(
    ("query", "key", "descending"),
    [
        ({"sort": "tool"}, "tool", False),
        ({"sort": "tool", "order": "desc"}, "tool", True),
        ({"sort": "tool", "order": "sideways"}, "tool", False),
    ],
)
def test_the_query_chooses_the_column_and_the_direction(query, key, descending):
    choice = choice_of(query)

    assert (choice.column.key, choice.descending) == (key, descending)


def test_only_the_sorted_header_has_a_sort_and_its_link_asks_the_other_direction():
    ascending = headers_of(choice_of({"sort": "tool"}))
    descending = headers_of(choice_of({"sort": "tool", "order": "desc"}))

    assert [h.sort for h in ascending if h.sort] == ["ascending"]
    assert ascending[1].url == "?sort=tool&order=desc"
    assert ascending[3].url == "?sort=agent"
    assert [h.sort for h in descending if h.sort] == ["descending"]
    assert descending[1].url == "?sort=tool"
