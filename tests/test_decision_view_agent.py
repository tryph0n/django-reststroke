"""The decision view tells what the agent is for, its tools and who may decide (#444)."""

import pytest
from arrival_requests import arrived_call
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.urls import reverse
from requesters import make_known
from tools import allow_decisions, client_of, reviewed_tool, search_tool

from reststroke.models import Agent, AgentToolRight, Call, DecisionRight, Tool
from reststroke.pages.decision_view import build_decision_view

pytestmark = pytest.mark.django_db

RLO = chr(0x202E)
OUTSIDE_ALERT = "Hors de la liste d’outils de l’agent"


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def call(tool):
    make_known(tool)
    return arrived_call()


@pytest.fixture
def reader():
    return get_user_model().objects.create_superuser("reader")


def view_of(call, reader):
    return build_decision_view(Call.objects.get(pk=call.pk), reader)


def pages(call):
    return {
        "inbox": reverse("reststroke_inbox:decision", args=[call.pk]),
        "admin": reverse("admin:reststroke_call_refuse", args=[call.pk]),
    }


def add_to_list(call, *tools):
    for tool in tools:
        AgentToolRight.objects.get_or_create(agent=call.agent, tool=tool)


def test_the_view_gives_the_purpose_the_contact_the_tools_and_the_groups(
    call, tool, reader
):
    group_z, group_a = (
        Group.objects.create(name="zeta"),
        Group.objects.create(name="alpha"),
    )
    for group in (group_z, group_a):
        DecisionRight.objects.create(tool=tool, group=group)
    Agent.objects.filter(pk=call.agent_id).update(
        purpose="Answers the questions\nabout invoices", contact=group_a
    )
    add_to_list(
        call,
        reviewed_tool(server="crm", name="read"),
        reviewed_tool(server="docs", name="list"),
    )

    view = view_of(call, reader)

    assert view.agent_purpose == "Answers the questions\nabout invoices"
    assert view.agent_contact == "alpha"
    assert view.agent_tools == ["crm/read", "docs/list", "docs/search"]
    assert view.deciding_groups == ["alpha", "zeta"]
    assert view.tool_outside_list is False


def test_the_view_shows_the_alert_while_the_tool_is_outside_the_list(
    call, tool, reader
):
    AgentToolRight.objects.filter(agent=call.agent_id).delete()
    assert view_of(call, reader).tool_outside_list is True

    add_to_list(call, tool)
    assert view_of(call, reader).tool_outside_list is False

    add_to_list(call, reviewed_tool(server="crm", name="read"))
    AgentToolRight.objects.filter(tool=tool).delete()
    assert view_of(call, reader).tool_outside_list is True


def test_a_removed_tool_gives_no_alert_and_no_group(call, tool, reader):
    group = Group.objects.create(name="deciders")
    DecisionRight.objects.create(tool=tool, group=group)
    AgentToolRight.objects.filter(agent=call.agent_id).delete()
    Tool.objects.filter(pk=tool.pk).delete()

    view = view_of(call, reader)

    assert view.tool_outside_list is False
    assert view.tool_removed is True
    assert view.deciding_groups == []


@pytest.mark.parametrize("page", ["inbox", "admin"])
def test_the_page_shows_each_case_of_an_agent_with_nothing_written(call, reader, page):
    AgentToolRight.objects.filter(agent=call.agent_id).delete()

    html = client_of(reader).get(pages(call)[page]).content.decode()

    assert OUTSIDE_ALERT in html
    assert "Écrit par un administrateur" not in html
    assert "Aucun rôle n’est écrit pour cet agent." in html
    assert "Cet agent n’a pas de groupe de contact." in html
    assert "La liste d’outils de cet agent est vide." in html
    assert "Seul un superutilisateur peut décider." in html


@pytest.mark.parametrize("page", ["inbox", "admin"])
def test_the_page_shows_what_is_written_and_the_superuser_line(
    call, tool, reader, page
):
    group = allow_decisions(reader, tool)
    Agent.objects.filter(pk=call.agent_id).update(
        purpose="Answers invoices", contact=group
    )

    html = client_of(reader).get(pages(call)[page]).content.decode()

    assert "Écrit par un administrateur</span> Answers invoices" in html
    assert "docs/search" in html
    assert "reader-group" in html
    assert "Un superutilisateur actif peut aussi décider." in html
    assert OUTSIDE_ALERT not in html
    assert "Seul un superutilisateur peut décider." not in html


@pytest.mark.parametrize("page", ["inbox", "admin"])
def test_a_format_character_shows_as_an_escape_and_never_raw(call, tool, reader, page):
    group = Group.objects.create(name=f"te{RLO}am")
    DecisionRight.objects.create(tool=tool, group=group)
    Agent.objects.filter(pk=call.agent_id).update(purpose=f"buy{RLO}er", contact=group)
    add_to_list(call, reviewed_tool(server=f"sr{RLO}v", name=f"to{RLO}ol"))

    html = client_of(reader).get(pages(call)[page]).content.decode()

    for text in ("buy\\u202eer", "te\\u202eam", "sr\\u202ev/to\\u202eol"):
        assert text in html
    assert RLO not in html


@pytest.mark.parametrize("place", ["contact", "tool", "deciding group"])
def test_a_line_feed_in_a_name_shows_as_a_line_break(call, tool, reader, place):
    name = "first\nsecond"
    group = Group.objects.create(name=name if place != "tool" else "plain")
    if place == "deciding group":
        DecisionRight.objects.create(tool=tool, group=group)
    if place == "contact":
        Agent.objects.filter(pk=call.agent_id).update(contact=group)
    if place == "tool":
        add_to_list(call, reviewed_tool(server="crm", name=name))

    html = client_of(reader).get(pages(call)["inbox"]).content.decode()

    expected = "first<br>second" if place != "tool" else "crm/first<br>second"
    assert expected in html
