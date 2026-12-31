"""The long values of a call on the decision page: all shown, the end said, Accept after."""

import re

import pytest
from django.utils import translation
from inbox_helpers import arrive, url
from requesters import make_known
from tools import client_of, person, reviewed_tool

from reststroke.pages.long_values import (
    is_long,
    reminder_text,
    short_text,
    size_text,
)

pytestmark = pytest.mark.django_db

NBSP = chr(0xA0)
ANY_TEXT = {"type": "string", "allow_control": True, "allow_format": True}
HIDDEN = chr(0x200B)
HIDDEN_NAME = "na" + HIDDEN + "me"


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


@pytest.mark.parametrize(
    ("raw", "shown", "size"),
    [
        ("x" * 120, "x" * 120, ""),
        ("x" * 121, "x" * 100 + "…", "121 characters"),
        ("x" * 99 + HIDDEN * 22, "x" * 99 + "\\u200b…", "231 characters"),
        ("one\ntwo", "one two", ""),
        ("x" * 110 + "\n" * 10 + "y", "x" * 100 + "…", "121 characters"),
        ("x" * 110 + "\n" * 11 + "y", "x" * 100 + "…", "12 lines"),
    ],
    ids=[
        "120-characters-whole",
        "121-characters-cut",
        "cut-before-the-escape-and-counted-after",
        "line-break-as-a-space",
        "11-lines-in-characters",
        "12-lines-in-lines",
    ],
)
def test_a_list_shows_the_start_and_the_size_of_a_value_over_120_characters(
    raw, shown, size
):
    with translation.override("en"):
        assert short_text(raw) == (shown, size)


@pytest.fixture
def decider():
    tool = reviewed_tool(
        server="docs",
        name="search",
        sends_data_out=False,
        arguments={
            "query": ANY_TEXT,
            "big": {**ANY_TEXT, "required": False},
            HIDDEN_NAME: {**ANY_TEXT, "required": False},
        },
        main_argument="query",
    )
    make_known(tool, call_right=False)
    return person("decider", tool)


def page_of(decider, arguments):
    call = arrive(arguments=arguments)
    return client_of(decider).get(url("decision", call)).content.decode()


@pytest.mark.parametrize(
    "value",
    ["x" * 5200, "line\n" * 12],
    ids=["5200-characters", "12-lines"],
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


@pytest.mark.parametrize(
    ("arguments", "shown", "absent"),
    [
        (
            {"query": "a" + chr(0x200B) + "b", "big": "x" * 481 + NBSP},
            [
                '<dd>a<span class="reststroke-escape">\\u200b</span>b</dd>',
                '<span class="reststroke-escape">\\u00a0</span></dd>',
            ],
            [chr(0x200B)],
        ),
        (
            {"query": "q", HIDDEN_NAME: "v"},
            ['<dt>na<span class="reststroke-escape">\\u200b</span>me</dt>'],
            [chr(0x200B)],
        ),
        (
            {"query": "<b>x</b>"},
            ["<dd>&lt;b&gt;x&lt;/b&gt;</dd>"],
            ["<b>x</b>"],
        ),
    ],
    ids=["hidden-in-a-value", "hidden-in-a-name", "html-in-a-value"],
)
def test_a_value_and_a_name_show_as_text_with_each_hidden_character_as_its_code(
    decider, arguments, shown, absent
):
    page = page_of(decider, arguments)

    assert all(fragment in page for fragment in shown)
    # The value of a button "is wrong" is the exact name sent back, not shown.
    shown_page = re.sub(r'(<button[^>]*name="wrong") value="[^"]*"', r"\1", page)
    assert not any(fragment in shown_page for fragment in absent)


def test_the_reminder_before_the_decision_keeps_the_request_the_main_value_and_the_sizes(
    decider,
):
    arguments = {"query": "main-6d1f", "big": "x" * 481, HIDDEN_NAME: "short-3c9a"}
    call = arrive(arguments=arguments, requester_message="request-4b7e")

    page = client_of(decider).get(url("decision", call)).content.decode()

    recall = re.search(
        r'<div class="reststroke-recall".*?</div>', page, re.DOTALL
    ).group()
    assert "request-4b7e" in recall
    assert "main-6d1f" in recall
    assert "481 caractères, à lire plus haut" in recall
    assert "short-3c9a" not in recall


def test_the_first_button_of_the_accept_form_guards_the_enter_key(decider):
    page = page_of(decider, {"query": "q"})

    form = re.search(
        r'<form[^>]*id="reststroke-accept-form".*?</form>', page, re.DOTALL
    )
    first_button = re.search(r"<button[^>]*>", form.group()).group()
    assert 'formmethod="dialog"' in first_button
    assert "hidden" in first_button


def test_a_long_main_argument_comes_first_among_the_long_values(decider):
    page = page_of(decider, {"big": "y" * 600, "query": "q" * 600})

    assert page.index("Fin de <code>query</code>.") < page.index(
        "Fin de <code>big</code>."
    )
    assert '<dl class="reststroke-main' not in page


def test_a_call_with_no_reason_and_no_quoted_text_has_no_label_for_them(decider):
    page = page_of(decider, {"query": "q"})

    assert "La raison que donne l’agent" not in page
    assert "reststroke-why-text" not in page


def test_the_details_say_that_the_agent_names_the_session(decider):
    page = page_of(decider, {"query": "q"})

    assert "Il a pu envoyer d’autres appels sous une autre référence." in page
