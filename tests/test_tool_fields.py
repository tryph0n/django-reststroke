"""An administrator says what a tool does and which argument matters most."""

import json

import pytest
from admin_pages import post_page
from arrival_requests import arrived_call
from declarations import OPEN
from django.forms import modelform_factory
from django.urls import reverse
from requesters import make_known
from tools import (
    client_of,
    reviewed_tool,
    search_tool,
    staff,
    superuser,
    tool_form_data,
)

from reststroke.admin.tools import _ToolForm
from reststroke.models import Tool, ToolMarkEntry

pytestmark = pytest.mark.django_db

RLO = chr(0x202E)


def change_url(tool):
    return reverse("admin:reststroke_tool_change", args=[tool.pk])


def form(tool, **fields):
    """Return the form data that keeps the declaration of ``tool``."""
    return tool_form_data(
        sends_data_out="", arguments=json.dumps(tool.arguments), **fields
    )


def post_form(client, tool, **fields):
    return post_page(client, change_url(tool), form(tool, **fields))


def decision_page(call, reader, name="inbox"):
    url = {
        "inbox": reverse("reststroke_inbox:decision", args=[call.pk]),
        "admin": reverse("admin:reststroke_call_refuse", args=[call.pk]),
    }[name]
    response = client_of(reader).get(url)
    assert response.status_code == 200
    return response.content.decode()


@pytest.fixture
def tool():
    return search_tool()


def test_a_writer_sets_both_fields_and_the_reviewed_tool_stays_reviewed(client, tool):
    client.force_login(staff("writer", right_on=tool))

    response = post_form(
        client, tool, what_it_does="Searches the docs.", main_argument="query"
    )

    assert response.status_code == 302
    tool = Tool.objects.get()
    assert (tool.what_it_does, tool.main_argument) == ("Searches the docs.", "query")
    assert not tool.to_review
    assert not ToolMarkEntry.objects.exists()


@pytest.mark.parametrize(
    ("arguments", "main", "message"),
    [
        (json.dumps(OPEN), "nope", True),
        ("{}", "query", True),
        ("not json", "query", False),
    ],
    ids=["never-declared", "dropped-by-the-same-save", "declaration-fails-its-check"],
)
def test_the_form_refuses_a_main_argument_that_its_declaration_does_not_hold(
    client, tool, arguments, main, message
):
    client.force_login(staff("writer", right_on=tool))
    url = change_url(tool)

    response = post_page(
        client,
        url,
        tool_form_data(sends_data_out="", arguments=arguments, main_argument=main),
    )

    assert response.status_code == 200
    assert (
        "Cet outil ne déclare pas cet argument." in response.content.decode()
    ) is message
    assert Tool.objects.get().main_argument == ""
    assert Tool.objects.get().arguments == OPEN


def test_a_form_without_the_declaration_checks_the_name_against_the_stored_one(tool):
    form_class = modelform_factory(Tool, form=_ToolForm, fields=["main_argument"])

    bound = form_class({"main_argument": "not_declared"}, instance=tool)

    assert not bound.is_valid()
    assert bound.errors.as_data()["main_argument"][0].code == "invalid_choice"


def test_a_main_argument_with_spaces_is_stored_as_chosen_not_as_its_trimmed_twin(
    client,
):
    declaration = {" q ": {"type": "string"}, "q": {"type": "string"}}
    tool = reviewed_tool(
        server="docs", name="search", sends_data_out=False, arguments=declaration
    )
    client.force_login(staff("writer", right_on=tool))

    response = post_form(client, tool, main_argument=" q ")

    assert response.status_code == 302
    assert Tool.objects.get().main_argument == " q "


def test_a_new_declaration_without_the_main_argument_breaks_no_page_and_the_form_says_so(
    client, tool
):
    tool.main_argument = "query"
    tool.save()
    make_known(tool)
    call = arrived_call()
    tool.arguments = {key: OPEN[key] for key in OPEN if key != "query"}
    tool.save()
    assert tool.main_argument_in_force == ""

    html = decision_page(call, superuser("reader"))
    client.force_login(superuser("admin"))
    change = client.get(change_url(tool)).content.decode()

    assert "Argument principal" not in html
    assert "query (n’est plus déclaré)" in change


def test_a_read_only_page_says_that_the_main_argument_is_no_longer_declared_and_shows_hidden_characters(
    client,
):
    tool = reviewed_tool(
        server="docs",
        name="search",
        sends_data_out=False,
        arguments={},
        main_argument="query",
        what_it_does=f"Searches{RLO}.",
        what_to_check=f"Check{RLO}.",
    )
    client.force_login(staff("viewer", codenames=("view_tool",)))

    html = client.get(change_url(tool)).content.decode()

    assert "query (n’est plus déclaré)" in html
    assert "Searches\\u202e." in html
    assert "Check\\u202e." in html
    assert RLO not in html


def test_the_choices_of_the_form_show_the_hidden_characters_of_the_names(client):
    tool = reviewed_tool(
        server="docs",
        name="search",
        sends_data_out=False,
        arguments={f"a{RLO}b": {"type": "string"}},
    )
    client.force_login(superuser("admin"))

    html = client.get(change_url(tool)).content.decode()

    select = html.split('name="main_argument"')[1].split("</select>")[0]
    assert "a\\u202eb</option>" in select


def test_a_tool_with_no_arguments_has_only_the_empty_choice_and_a_page_that_opens(
    client,
):
    tool = reviewed_tool(server="docs", name="search", sends_data_out=False)
    make_known(tool)
    client.force_login(superuser("admin"))

    change = client.get(change_url(tool)).content.decode()

    select = change.split('name="main_argument"')[1].split("</select>")[0]
    assert select.count("<option") == 1
    assert "Aucun argument principal" in select
    assert decision_page(arrived_call(arguments={}), superuser("reader"))


@pytest.mark.parametrize("name", ["inbox", "admin"])
def test_the_decision_page_shows_the_sentence_and_the_main_argument_first(tool, name):
    make_known(tool)
    Tool.objects.filter(pk=tool.pk).update(
        what_it_does=f"Searches{RLO} the docs.", main_argument="query"
    )
    call = arrived_call(arguments={"a": "first-value", "query": "main-value"})

    html = decision_page(call, superuser("reader"), name)

    assert "Searches\\u202e the docs." in html
    assert RLO not in html
    assert html.index("main-value") < html.index("first-value")
    assert html.count("Argument principal") == (name == "admin")
    assert "Aucune phrase ne dit ce que fait cet outil" not in html


def test_a_tool_with_no_sentence_shows_its_exact_name_and_the_unwritten_text(tool):
    make_known(tool)
    call = arrived_call()

    html = decision_page(call, superuser("reader"))

    assert (
        "<code>docs/search</code>" in html
        and "Aucune phrase ne dit ce que fait cet outil\u00a0: un administrateur "
        "peut l’écrire."
        in html
    )
