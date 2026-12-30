"""The long values of a call on the decision page: all shown, the end said, Accept after."""

import pytest
from django.utils import translation
from inbox_helpers import arrive, url
from requesters import make_known
from tools import client_of, person, reviewed_tool

from reststroke.pages.long_values import is_long, reminder_text, size_text

pytestmark = pytest.mark.django_db

NBSP = chr(0xA0)
ANY_TEXT = {"type": "string", "allow_control": True, "allow_format": True}


@pytest.mark.parametrize(
    ("text", "long"),
    [
        ("\n".join(["x"] * 11), False),
        ("\n".join(["x"] * 12), True),
        ("x" * 480, False),
        ("x" * 481, True),
    ],
    ids=["11-lines", "12-lines", "480-characters", "481-characters"],
)
def test_a_value_is_long_from_12_lines_or_over_480_characters(text, long):
    assert is_long(text) is long


@pytest.mark.parametrize(
    ("text", "size", "reminder"),
    [
        ("short", "", "short"),
        (
            "\n".join(["x"] * 12),
            "12 lines, all shown",
            "12 lines: read them above",
        ),
        (
            "x" * 481,
            "481 characters, all shown",
            "481 characters: read them above",
        ),
    ],
    ids=["short", "many-lines", "many-characters"],
)
def test_a_long_value_tells_its_size_and_the_reminder_points_to_it(
    text, size, reminder
):
    with translation.override("en"):
        assert size_text(text) == size
        assert reminder_text(text) == reminder


@pytest.fixture
def decider():
    tool = reviewed_tool(
        server="docs",
        name="search",
        sends_data_out=False,
        arguments={"query": ANY_TEXT, "big": {**ANY_TEXT, "required": False}},
        main_argument="query",
    )
    make_known(tool, call_right=False)
    return person("decider", tool)


def page_of(decider, arguments):
    call = arrive(arguments=arguments)
    return client_of(decider).get(url("decision", call)).content.decode()


@pytest.mark.parametrize(
    "value",
    ["x" * 5200, NBSP * 300, "word" * 120 + "y" + "z" * 1, "line\n" * 12],
    ids=["5200-characters", "300-hidden-characters", "one-long-word", "12-lines"],
)
def test_a_long_value_is_shown_to_its_end_and_accept_comes_after_it(decider, value):
    page = page_of(decider, {"query": "q", "big": value})

    end = page.index("Fin de <code>big</code>.")
    accept = page.index('id="reststroke-accept-form"')
    assert end < accept
    assert "reststroke-recall" in page


def test_a_call_with_short_values_has_no_end_line_and_no_recall(decider):
    page = page_of(decider, {"query": "short", "big": "also short"})

    assert "Fin de <code>" not in page
    assert "reststroke-recall" not in page


@pytest.mark.parametrize(
    ("query", "large"),
    [("q" * 120, True), ("q" * 121, False)],
    ids=["120-characters", "121-characters"],
)
def test_a_main_argument_of_more_than_120_characters_is_not_in_the_large_type(
    decider, query, large
):
    page = page_of(decider, {"query": query})

    assert ("reststroke-plain" not in page) is large


def test_a_hidden_character_shows_as_its_code_in_a_value_and_in_the_reminder(
    decider,
):
    page = page_of(decider, {"query": "a" + chr(0x200B) + "b", "big": "x" * 481 + NBSP})

    assert '<dd>a<span class="reststroke-escape">\\u200b</span>b</dd>' in page
    assert '<span class="reststroke-escape">\\u00a0</span></dd>' in page
    assert chr(0x200B) not in page


def test_a_long_main_argument_comes_first_among_the_long_values(decider):
    page = page_of(decider, {"big": "y" * 600, "query": "q" * 600})

    assert page.index("Fin de <code>query</code>.") < page.index(
        "Fin de <code>big</code>."
    )
    assert '<dl class="reststroke-main' not in page
