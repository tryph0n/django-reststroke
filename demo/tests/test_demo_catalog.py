"""The French catalog of the demo follows the texts that its code marks."""

import pytest
from demo_catalog import compiled_catalog, marked_texts, problems
from test_demo_apostrophe import STRAIGHT_ELISION
from test_demo_spaces import ORDINARY_SPACE


@pytest.mark.parametrize(
    ("marked", "catalog", "expected"),
    [
        pytest.param({"a"}, {"a": "A"}, [], id="in-step"),
        pytest.param({"a", "b"}, {"a": "A"}, ["not in the catalog: 'b'"], id="missing"),
        pytest.param(
            {"a"}, {"a": "A", "b": "B"}, ["no longer marked: 'b'"], id="obsolete"
        ),
    ],
)
def test_problems_names_each_way_a_catalog_is_out_of_step(marked, catalog, expected):
    assert problems(marked, catalog) == expected


def test_the_compiled_catalog_has_a_french_text_for_each_marked_text_and_no_other():
    assert problems(marked_texts(), compiled_catalog()) == []


def test_the_french_texts_follow_the_typography_of_the_demo():
    french = compiled_catalog().values()

    assert [
        t for t in french if STRAIGHT_ELISION.search(t) or ORDINARY_SPACE.search(t)
    ] == []
