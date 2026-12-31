"""The admin records each change of the main argument that the check uses."""

import json

import pytest
from admin_pages import post_page
from django.db import DatabaseError
from django.test import Client
from django.urls import reverse
from tools import reviewed_tool, staff, tool_form_data

from reststroke.models import Tool, ToolMainArgumentEntry

pytestmark = pytest.mark.django_db

PLAIN = {"query": {"type": "string"}, "limit": {"type": "string"}}
TARGET = {**PLAIN, "query": {"type": "string", "target": True}}


def make_tool(declaration=PLAIN, main=""):
    return reviewed_tool(
        server="docs",
        name="search",
        sends_data_out=False,
        arguments=declaration,
        main_argument=main,
    )


def set_state(tool, declaration, main):
    """Put the tool in a state that no admin save recorded."""
    Tool.objects.filter(pk=tool.pk).update(arguments=declaration, main_argument=main)
    tool.refresh_from_db()
    return tool


@pytest.fixture
def tool():
    return make_tool()


@pytest.fixture
def writer(client, tool):
    """Log in a person who may change the tool."""
    user = staff("writer", right_on=tool)
    client.force_login(user)
    return user


def post(client, tool, declaration=None, main=None):
    """Post what a person types: the declaration, and the choice of the list."""
    declaration = tool.arguments if declaration is None else declaration
    main = tool.main_argument if main is None else main
    return post_page(
        client,
        reverse("admin:reststroke_tool_change", args=[tool.pk]),
        tool_form_data(arguments=json.dumps(declaration), main_argument=main),
    )


def entries():
    return [
        (e.old_argument, e.old_is_target, e.new_argument, e.new_is_target)
        for e in ToolMainArgumentEntry.objects.all()
    ]


def test_a_first_choice_a_change_and_an_emptying_each_add_one_entry(
    client, writer, tool
):
    for main in ("query", "limit", ""):
        assert post(client, tool, main=main).status_code == 302
        tool.refresh_from_db()
        assert tool.main_argument == main

    assert entries() == [
        ("", False, "query", False),
        ("query", False, "limit", False),
        ("limit", False, "", False),
    ]


def test_an_entry_names_the_tool_and_the_person(client, writer, tool):
    post(client, tool, main="query")

    entry = ToolMainArgumentEntry.objects.get()
    assert (entry.actor, entry.tool, entry.server_name, entry.tool_name) == (
        writer,
        tool,
        "docs",
        "search",
    )


def test_a_save_that_changes_neither_the_argument_nor_its_mark_adds_no_entry(
    client, writer, tool
):
    tool = set_state(tool, TARGET, "query")
    other = {**TARGET, "limit": {"type": "string", "required": False}}

    assert post(client, tool).status_code == 302
    assert post(client, tool, declaration=other).status_code == 302

    assert Tool.objects.get().arguments == other
    assert not ToolMainArgumentEntry.objects.exists()


def test_a_declaration_that_drops_the_argument_and_one_that_brings_it_back_each_add_one(
    client, writer, tool
):
    tool = set_state(tool, PLAIN, "query")
    dropped = {"limit": PLAIN["limit"]}

    assert post(client, tool, declaration=dropped).status_code == 302
    assert Tool.objects.get().main_argument == "query"
    assert post(client, tool, declaration=PLAIN).status_code == 302

    assert entries() == [
        ("query", False, "", False),
        ("", False, "query", False),
    ]


def test_a_declaration_that_drops_an_argument_already_dropped_adds_none(
    client, writer, tool
):
    tool = set_state(tool, PLAIN, "query")
    post(client, tool, declaration={"limit": PLAIN["limit"]})

    assert post(client, tool, declaration={}).status_code == 302

    assert entries() == [("query", False, "", False)]


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        (PLAIN, TARGET, ("query", False, "query", True)),
        (TARGET, PLAIN, ("query", True, "query", False)),
    ],
    ids=["mark-put", "mark-taken-away"],
)
def test_a_declaration_that_puts_or_takes_away_the_mark_target_adds_one_entry(
    client, writer, tool, before, after, expected
):
    tool = set_state(tool, before, "query")

    assert post(client, tool, declaration=after).status_code == 302

    assert entries() == [expected]


def test_a_mark_on_another_argument_than_the_main_one_adds_none(client, writer, tool):
    tool = set_state(tool, PLAIN, "query")
    after = {**PLAIN, "limit": {"type": "string", "target": True}}

    assert post(client, tool, declaration=after).status_code == 302

    assert not ToolMainArgumentEntry.objects.exists()


def test_a_choice_and_a_mark_changed_in_one_save_add_one_entry(client, writer, tool):
    tool = set_state(tool, PLAIN, "query")
    after = {**PLAIN, "limit": {"type": "string", "target": True}}

    assert post(client, tool, declaration=after, main="limit").status_code == 302

    assert entries() == [("query", False, "limit", True)]


def test_a_choice_and_a_declaration_that_drops_the_old_one_add_one_entry(
    client, writer, tool
):
    tool = set_state(tool, PLAIN, "query")

    post(client, tool, declaration={"limit": PLAIN["limit"]}, main="limit")

    assert entries() == [("query", False, "limit", False)]


def test_a_refused_form_and_a_failed_entry_leave_no_entry_and_no_change(
    client, writer, tool, monkeypatch
):
    assert post(client, tool, main="nope").status_code == 200
    assert not ToolMainArgumentEntry.objects.exists()

    def failing(self, *args, **kwargs):
        raise DatabaseError("entry refused")

    monkeypatch.setattr(ToolMainArgumentEntry, "save", failing)
    failing_client = Client(raise_request_exception=False)
    failing_client.force_login(writer)

    assert post(failing_client, tool, main="query").status_code == 500

    assert Tool.objects.get().main_argument == ""
    assert not ToolMainArgumentEntry.objects.exists()
