"""An administrator says what a tool does and which argument matters most."""

import json

import pytest
from admin_pages import post_page
from arrival_requests import arrived_call
from declarations import OPEN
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

from reststroke.models import Tool, ToolMarkEntry
from reststroke.pages.decision_view import build_decision_view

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


def test_a_person_with_only_the_model_permission_cannot_set_either_field(client, tool):
    client.force_login(staff("no_right"))

    response = post_form(
        client, tool, what_it_does="Searches the docs.", main_argument="query"
    )

    assert response.status_code == 403
    tool = Tool.objects.get()
    assert (tool.what_it_does, tool.main_argument) == ("", "")


def test_the_form_refuses_a_main_argument_that_the_tool_does_not_declare(client, tool):
    client.force_login(staff("writer", right_on=tool))

    response = post_form(client, tool, main_argument="nope")

    assert response.status_code == 200
    assert "Cet outil ne déclare pas cet argument." in response.content.decode()
    assert Tool.objects.get().main_argument == ""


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
    assert "Aucune phrase ne dit ce que fait cet outil" not in html


@pytest.mark.parametrize("name", ["inbox", "admin"])
def test_a_tool_with_no_sentence_shows_its_exact_name_and_the_unwritten_text(
    tool, name
):
    make_known(tool)
    call = arrived_call()

    html = decision_page(call, superuser("reader"), name)

    assert (
        "<strong>docs/search</strong>:" in html
        and "Aucune phrase ne dit ce que fait cet outil : un administrateur "
        "peut l’écrire."
        in html
    )


def test_a_call_of_a_removed_tool_shows_no_sentence_and_no_main_argument(tool):
    make_known(tool)
    call = arrived_call()
    Tool.objects.filter(pk=tool.pk).delete()

    view = build_decision_view(type(call).objects.get(pk=call.pk), superuser("r"))

    assert (view.tool_what_it_does, view.main_argument) == ("", "")
