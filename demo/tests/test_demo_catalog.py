"""The French catalog of the demo follows the texts that its code marks."""

import pytest
from demo_catalog import PO, marked_texts, po_entries, problems
from django.utils import translation
from test_demo_apostrophe import STRAIGHT_ELISION
from test_demo_spaces import ORDINARY_SPACE


@pytest.mark.parametrize(
    ("marked", "entries", "expected"),
    [
        pytest.param({"a"}, {"a": ("A", False)}, [], id="in-step"),
        pytest.param(
            {"a", "b"}, {"a": ("A", False)}, ["not in the catalog: 'b'"], id="missing"
        ),
        pytest.param(
            {"a"},
            {"a": ("A", False), "b": ("B", False)},
            ["no longer marked: 'b'"],
            id="obsolete",
        ),
        pytest.param(
            {"a"}, {"a": ("", False)}, ["no French text: 'a'"], id="untranslated"
        ),
        pytest.param({"a"}, {"a": ("A", True)}, ["fuzzy: 'a'"], id="fuzzy"),
    ],
)
def test_problems_names_each_way_a_catalog_is_out_of_step(marked, entries, expected):
    assert problems(marked, entries) == expected


def test_po_entries_reads_a_text_on_several_lines_and_its_flag():
    text = (
        'msgid ""\nmsgstr ""\n"Language: fr\\n"\n\n'
        '#, fuzzy\nmsgid ""\n"one "\n"two"\nmsgstr "un "\n"deux"\n'
    )

    assert po_entries(text) == {"one two": ("un deux", True)}


def test_the_catalog_has_a_french_text_for_each_marked_text_and_no_other():
    entries = po_entries(PO.read_text("utf-8"))

    assert problems(marked_texts(), entries) == []


def test_the_compiled_catalog_gives_the_french_text_of_the_po_file():
    entries = po_entries(PO.read_text("utf-8"))

    with translation.override("fr"):
        shown = {text: translation.gettext(text) for text in entries}

    assert shown == {text: french for text, (french, _) in entries.items()}


def test_the_french_texts_follow_the_typography_of_the_demo():
    french = [french for french, _ in po_entries(PO.read_text("utf-8")).values()]

    assert [
        t for t in french if STRAIGHT_ELISION.search(t) or ORDINARY_SPACE.search(t)
    ] == []
