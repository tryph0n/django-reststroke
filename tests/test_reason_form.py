"""The reasons of a refusal and the details, for each page that refuses a call."""

import re

import pytest
from django.http import QueryDict
from django.template.loader import render_to_string
from django.utils import translation
from inbox_helpers import arrive
from requesters import make_known
from tools import person, search_tool

from reststroke.pages.reason_form import ReasonForm, reason_form


def form(posted=None, *, arguments=("query", "limit"), **kinds):
    """Return the form of a page. ``posted`` is a query string, as a browser sends it."""
    data = None if posted is None else QueryDict(posted)
    return ReasonForm(
        data, arguments=arguments, guarantee="Final.", readers="Read by all.", **kinds
    )


def shown(refusal_form):
    with translation.override("en"):
        return render_to_string(
            "reststroke/reasons.html", {"refusal_form": refusal_form}
        )


def element(html, id_):
    """Return the opening tag that has the id."""
    return re.search(rf'<[^>]*\bid="{id_}"[^>]*>', html).group()


@pytest.mark.parametrize(
    ("arguments", "wrong_value"),
    [
        ([], []),
        (["a", "b", "c", "d"], [("wrong", name) for name in "abcd"]),
        (["a", "b", "c", "d", "e"], [("reason", "wrong_value")]),
        (None, [("reason", "wrong_value")]),
    ],
    ids=["no argument", "four", "five", "several calls"],
)
def test_a_wrong_value_has_one_button_for_each_argument_up_to_four(
    arguments, wrong_value
):
    buttons = [(b.name, b.value) for b in form(arguments=arguments).buttons]

    assert buttons == [
        ("reason", "not_requested"),
        *wrong_value,
        ("reason", "against_policy"),
        ("reason", "other"),
    ]


@pytest.mark.parametrize(
    ("posted", "arguments", "code", "details"),
    [
        ("reason=against_policy&details=", ["query"], "against_policy", ""),
        ("reason=other&details=+a+text+", ["query"], "other", "a text"),
        ("wrong=query&details=+", ["query"], "wrong_value", "query"),
        ("wrong=query&details=too+wide", ["query"], "wrong_value", "query: too wide"),
        ("wrong=a%0D%0Ab&details=", ["a\nb"], "wrong_value", "a\nb"),
    ],
    ids=[
        "no details needed",
        "details",
        "argument alone",
        "argument and details",
        "line feed in the name, as a browser posts it",
    ],
)
def test_a_button_gives_its_code_and_the_details_start_with_the_argument(
    posted, arguments, code, details
):
    refusal_form = form(posted, arguments=arguments)

    assert refusal_form.is_valid()
    assert refusal_form.cleaned_data == {"reason_code": code, "details": details}


NO_REASON = "Nothing is sent: choose a reason to refuse."
NO_DETAILS = "Nothing is sent: this reason needs details."


@pytest.mark.parametrize(
    ("posted", "arguments", "line", "place", "error"),
    [
        ("details=my+text", 2, NO_REASON, "reststroke-why_error", "Choose a reason"),
        ("wrong=x&details=t", 2, NO_REASON, "reststroke-why_error", "Choose a reason"),
        ("reason=other&details=+", 2, NO_DETAILS, "id_details", "needs details"),
        ("reason=wrong_value", 5, NO_DETAILS, "id_details", "needs details"),
        ("reason=other&details=%00", 2, "Null characters", "id_details", "Null"),
    ],
    ids=[
        "Enter in the details",
        "not an argument of the call",
        "white space only",
        "which value",
        "error of the field",
    ],
)
def test_a_refusal_with_no_reason_or_no_details_gets_its_error_and_the_focus(
    posted, arguments, line, place, error
):
    names = ["a", "b", "c", "d", "e"][:arguments]
    refusal_form = form(posted, arguments=names)

    assert not refusal_form.is_valid()
    with translation.override("en"):
        top_line = refusal_form.top_line()
    html = shown(refusal_form)
    assert top_line.startswith(line)
    assert f'<a href="#{place}">Correct it</a>' in top_line
    assert re.findall(r"<[^>]* autofocus[^>]*>", html) == [element(html, place)]
    described = "id_details_error" if place == "id_details" else place
    assert re.search(rf'aria-describedby="[^"]*\b{described}"', html)
    assert error in html.split(f'id="{described}"')[1].split("</p>")[0]


@pytest.mark.parametrize(
    ("posted", "label"),
    [("reason=other&details=", "Details"), ("wrong=query", "Details, optional")],
    ids=["reason that needs details", "argument"],
)
def test_the_details_are_optional_unless_the_chosen_reason_needs_them(posted, label):
    html = shown(form(typed=QueryDict(posted)))

    assert f">{label}</label>" in html


def test_the_page_that_comes_back_keeps_the_text_and_names_the_chosen_argument():
    posted = QueryDict("wrong=na%E2%80%8Bme&details=my+text")
    refusal_form = form(arguments=["na\u200bme"], typed=posted)

    html = shown(refusal_form)

    name = '<code>na<span class="reststroke-escape">\\u200b</span>me</code>'
    assert f"Your choice: {name} is wrong. Nothing is sent." in html
    assert 'value="my text"' in element(html, "id_details")
    assert "reststroke-choice" in element(html, "id_details")
    assert html.count('class="reststroke-chosen"') == 1
    assert "reststroke-error" not in html


@pytest.mark.parametrize(
    ("typed", "comes_back"),
    [("", False), ("show_new_content=1&details=my+text", True), ("wrong=gone", False)],
    ids=["new page", "asks for the new content", "argument that is gone"],
)
def test_a_page_names_no_choice_that_nobody_made_or_that_has_no_button(
    typed, comes_back
):
    refusal_form = form(typed=QueryDict(typed))

    html = shown(refusal_form)

    assert refusal_form.comes_back is comes_back
    assert "Your choice" not in html
    assert "reststroke-chosen" not in html


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("language", "arguments", "own", "text"),
    [
        (
            "en",
            {"query": "x"},
            False,
            (
                "Read by requester and by the persons who can open the call, with your "
                "name. For a wrong value, say what is wrong with it."
            ),
        ),
        (
            "fr",
            {},
            False,
            (
                "Lue par requester et par les personnes qui peuvent ouvrir l’appel, avec "
                "votre nom."
            ),
        ),
        (
            "en",
            {},
            True,
            "Read by the persons who can open the call, with your name.",
        ),
        (
            "fr",
            {},
            True,
            "Lue par les personnes qui peuvent ouvrir l’appel, avec votre nom.",
        ),
    ],
    ids=["en, a value can be wrong", "fr, no value", "en, own call", "fr, own call"],
)
def test_the_form_of_a_call_says_who_reads_the_details(language, arguments, own, text):
    tool = search_tool()
    requester = make_known(tool)
    reader = requester if own else person("decider", tool)
    call = arrive(arguments=arguments)

    with translation.override(language):
        help_text = reason_form(call, reader).fields["details"].help_text

    assert help_text == text
