import json

import pytest
from admin_decisions_helpers import (
    accept_url,
    arrive,
    change_url,
    refuse_url,
)
from agents import agent_key, make_agent
from arrival_requests import change_field
from django.utils.html import escape
from tools import client_of

from reststroke.models import AgentSession
from reststroke.pages.decision_view import argument_rows

pytestmark = pytest.mark.django_db


def test_two_calls_with_the_same_tool_and_arguments_are_told_apart(known, decider):
    make_agent("second-agent")
    first = arrive(session_reference="session-a", origin_reference="origin-a")
    second = arrive(
        agent_key=agent_key("second-agent"),
        session_reference="session-b",
        origin_reference="origin-b",
    )
    assert first.arguments == second.arguments
    for call, agent, session, origin in (
        (first, "assistant", "session-a", "origin-a"),
        (second, "second-agent", "session-b", "origin-b"),
    ):
        url = accept_url(call)
        page = client_of(decider).get(url).content.decode()
        for label, text in (
            ("numéro", str(call.pk)),
            ("agent", agent),
            ("session", session),
            ("référence d’origine", origin),
        ):
            assert f"<tr><th>{label}</th><td>{text}</td></tr>" in page


def test_the_page_escapes_the_references_that_name_the_call(known, decider):
    call = arrive(session_reference="<b>s</b>", origin_reference="<i>o</i>")
    page = client_of(decider).get(refuse_url(call)).content.decode()
    for raw in ("<b>s</b>", "<i>o</i>"):
        assert f"<td>{raw}</td>" not in page
        assert f"<td>{escape(raw)}</td>" in page


def set_text(call, field, text):
    fields = {}
    if field == "session_reference":
        AgentSession.objects.filter(pk=call.session_id).update(reference=text)
    elif field == "arguments_key":
        fields = {"arguments": {text: "v"}}
    elif field == "arguments_value":
        fields = {"arguments": {"k": text}}
    else:
        fields = {field: text}
    change_field(call, **fields)


TEXT_FIELDS = (
    "requester_message",
    "justification",
    "evidence",
    "server_name",
    "tool_name",
    "session_reference",
    "origin_reference",
    "arguments_key",
    "arguments_value",
)


@pytest.mark.parametrize("field", TEXT_FIELDS)
def test_each_text_of_the_call_shows_a_hidden_character_as_an_escape(
    field, call, decider
):
    set_text(call, field, "a\u202eb\x7fc\x01d")
    url = accept_url(call)
    page = client_of(decider).get(url).content.decode()
    assert "\\\\u0001" not in page
    assert "a\\u202eb\\u007fc\\u0001d" in page
    assert not {"\u202e", "\x7f", "\x01"} & set(page)


@pytest.mark.parametrize("field", ["requester_message", "justification", "evidence"])
def test_a_line_feed_shows_as_a_line_break_and_a_carriage_return_as_an_escape(
    field, call, decider
):
    set_text(call, field, "a\nb\rc")
    page = client_of(decider).get(refuse_url(call)).content.decode()
    assert "a<br>b\\u000dc" in page


def test_a_long_text_is_in_the_page_in_full(call, decider):
    set_text(call, "justification", "x" * 10_000)
    page = client_of(decider).get(accept_url(call)).content.decode()
    assert f"<td>{'x' * 10_000}</td>" in page


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        ({"k": "a\nb"}, [("k", "a\nb")]),
        ({"k": ""}, [("k", '""')]),
        (
            {"n": 12.5, "t": True, "z": None},
            [("n", "12.5"), ("t", "true"), ("z", "null")],
        ),
        ({"o": {"z": 1, "a": [1, "é"]}}, [("o", '{"a":[1,"é"],"z":1}')]),
        ({"b": 1, "a": 2}, [("a", "2"), ("b", "1")]),
        ({"k\u202e": "v\x01"}, [("k\\u202e", "v\\u0001")]),
        ({"a": 1, "a\u200b": 2}, [("a", "1"), ("a\\u200b", "2")]),
        ({"k": "x" * 10_000}, [("k", "x" * 10_000)]),
        ({}, []),
    ],
    ids=[
        "line-feed",
        "empty-string",
        "scalars",
        "nested-object",
        "sorted-keys",
        "hidden-in-key-and-value",
        "keys-told-apart",
        "whole-value",
        "no-argument",
    ],
)
def test_the_argument_rows_show_one_row_per_key_with_the_whole_value(
    arguments, expected
):
    rows = argument_rows(arguments)

    assert [(row.key, row.text) for row in rows] == expected
    assert not any(row.is_main for row in rows)


@pytest.mark.parametrize(
    ("arguments", "main", "expected"),
    [
        ({"a": 1, "q": 2}, "q", [("q", True), ("a", False)]),
        ({"a": 1, "": 2}, "q", [("", False), ("a", False)]),
        ({"a": 1, "a\u200b": 2}, "a\u200b", [("a\\u200b", True), ("a", False)]),
    ],
    ids=[
        "main-first",
        "no-main-in-the-call-and-an-empty-name",
        "marks-only-the-raw-name",
    ],
)
def test_only_the_row_of_the_raw_main_argument_is_marked_and_it_comes_first(
    arguments, main, expected
):
    rows = argument_rows(arguments, main)

    assert [(row.key, row.is_main) for row in rows] == expected


def test_the_arguments_show_as_rows_and_as_the_same_indented_json_as_before(
    known, decider
):
    arguments = {"b": "x\ny", "a": {"z": [1]}, "e": ""}
    call = arrive()
    change_field(call, arguments=arguments)
    expected = escape(
        json.dumps(arguments, ensure_ascii=False, indent=2, sort_keys=True)
    )
    url = accept_url(call)
    page = client_of(decider).get(url).content.decode()
    assert "<summary>Arguments en JSON indenté</summary>" in page
    details = page.partition("<details>")[2].partition("</details>")[0]
    assert f"<pre>{expected}</pre>" in details
    assert "<tr><th>b</th><td>x<br>y</td></tr>" in page
    assert "<tr><th>e</th><td>&quot;&quot;</td></tr>" in page


@pytest.mark.parametrize(
    ("justification", "evidence", "shown"),
    [("why-1f", "", True), ("why-1f", "proof-1f", False), ("", "proof-1f", False)],
    ids=["empty-evidence", "given", "empty-justification"],
)
def test_empty_evidence_says_the_agent_cites_none(
    call, decider, justification, evidence, shown
):
    set_text(call, "justification", justification)
    set_text(call, "evidence", evidence)
    page = client_of(decider).get(accept_url(call)).content.decode()
    assert ("L’agent ne cite aucun texte." in page) is shown


def test_the_texts_of_the_agent_are_labelled_apart_from_the_message_of_the_requester(
    call, decider
):
    page = client_of(decider).get(accept_url(call)).content.decode()
    before, _, agent_part = page.partition("<h2>Texte de l’agent</h2>")
    assert "Message du demandeur, transmis par l’agent" in before
    assert "Message du demandeur" not in agent_part
    assert "<th>justification</th>" in agent_part
    assert "<th>texte que l’agent cite (non vérifié)</th>" in agent_part


def test_the_breadcrumb_links_to_the_page_of_the_call(known, decider):
    call = arrive()
    page = client_of(decider).get(accept_url(call)).content.decode()
    assert f'<li><a href="{change_url(call)}">{call}</a></li>' in page
    assert '<ol class="breadcrumbs reststroke-breadcrumbs">' in page


def test_the_heading_line_and_the_agent_row_show_a_hidden_character_as_an_escape(
    known, decider
):
    make_agent("hidden\u202eagent")
    call = arrive(agent_key=agent_key("hidden\u202eagent"))
    setattr(known, known.USERNAME_FIELD, "hidden\u200brequester")
    known.save()

    page = client_of(decider).get(refuse_url(call)).content.decode()

    assert "<tr><th>agent</th><td>hidden\\u202eagent</td></tr>" in page
    assert "Agent hidden\\u202eagent \u00b7 demandeur hidden\\u200brequester (" in page
    assert "\u202e" not in page
    assert "\u200b" not in page
