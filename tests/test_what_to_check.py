"""An administrator writes what to check for a tool or a kind of work."""

import pytest
from admin_pages import post_page
from arrival_requests import arrived_call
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

from reststroke.models import Call, KindOfWork, Tool, ToolMarkEntry
from reststroke.pages.decision_view import build_decision_view

pytestmark = pytest.mark.django_db

RLO = chr(0x202E)
TAG = "Écrit par un administrateur</span>"
INBOX_LABEL = "À vérifier, écrit par un administrateur</p>"


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def call(tool):
    make_known(tool)
    return arrived_call()


@pytest.fixture
def reader():
    return superuser("reader")


def page(call, reader, name):
    url = {
        "inbox": reverse("reststroke_inbox:decision", args=[call.pk]),
        "admin refuse": reverse("admin:reststroke_call_refuse", args=[call.pk]),
        "admin accept": reverse("admin:reststroke_call_accept", args=[call.pk]),
    }[name]
    response = client_of(reader).get(url)
    assert response.status_code == 200
    return response.content.decode()


def set_kinds(call, tool, call_kind, tool_kind):
    """Give the call ``call_kind`` and its tool ``tool_kind``, each with a text."""
    kinds = {
        name: KindOfWork.objects.create(name=name, what_to_check=f"check {name}")
        for name in (call_kind, tool_kind)
        if name
    }
    Call.objects.filter(pk=call.pk).update(kind=kinds.get(call_kind))
    Tool.objects.filter(pk=tool.pk).update(kind=kinds.get(tool_kind))


PAGES = ["inbox", "admin refuse", "admin accept"]


@pytest.mark.parametrize("name", PAGES)
def test_the_page_shows_the_text_of_the_tool_and_the_text_of_the_kind_of_the_call(
    call, tool, reader, name
):
    Tool.objects.filter(pk=tool.pk).update(what_to_check=f"read the\nquery{RLO}")
    set_kinds(call, tool, call_kind="Pay", tool_kind="Fetch")

    html = page(call, reader, name)

    if name == "inbox":
        assert html.count(INBOX_LABEL) == 1
        assert html.count("<p>read the<br>query\\u202e</p>") == 1
        assert html.count("<p>check Pay</p>") == 1
    else:
        assert html.count(f"{TAG} read the<br>query\\u202e") == 1
        assert html.count(f"{TAG} check Pay") == 1
    assert "check Fetch" not in html
    assert RLO not in html


@pytest.mark.parametrize("name", PAGES)
def test_the_texts_come_after_the_heading_of_the_comparison_and_before_its_two_sides(
    call, tool, reader, name
):
    Tool.objects.filter(pk=tool.pk).update(what_to_check="read the query")
    set_kinds(call, tool, call_kind="Pay", tool_kind=None)

    html = page(call, reader, name)

    before, after = {
        "inbox": ("Ce qui part si vous acceptez", "Vous décidez"),
    }.get(
        name,
        (
            "Comparez la demande et l’appel",
            "Message du demandeur, transmis par l’agent",
        ),
    )
    assert (
        html.index(before)
        < html.index("read the query")
        < html.index("check Pay")
        < html.index(after)
    )


@pytest.mark.parametrize("name", PAGES)
@pytest.mark.parametrize(
    ("tool_text", "kind_text", "shown", "hidden"),
    [
        ("", None, [], ["à vérifier pour"]),
        ("written", "", ["à vérifier pour l’outil"], ["à vérifier pour le type"]),
        ("", "Pay it", ["à vérifier pour le type"], ["à vérifier pour l’outil"]),
    ],
    ids=["nothing-written", "tool-only", "kind-only"],
)
def test_a_text_that_is_not_written_gives_no_label_and_no_line(
    call, tool, reader, name, tool_text, kind_text, shown, hidden
):
    Tool.objects.filter(pk=tool.pk).update(what_to_check=tool_text)
    if kind_text is not None:
        kind = KindOfWork.objects.create(name="Pay", what_to_check=kind_text)
        Call.objects.filter(pk=call.pk).update(kind=kind)

    html = page(call, reader, name)

    if name == "inbox":
        shown, hidden = ([INBOX_LABEL], []) if shown else ([], [INBOX_LABEL])
    assert all(label in html for label in shown)
    assert not any(label in html for label in hidden)
    assert "Aucun texte ne dit quoi vérifier" not in html


def test_a_call_whose_tool_was_removed_has_no_text_of_the_tool_and_keeps_its_kind(
    call, tool, reader
):
    set_kinds(call, tool, call_kind="Pay", tool_kind=None)
    Tool.objects.filter(pk=tool.pk).update(
        what_to_check="written", what_it_does="Searches.", main_argument="query"
    )
    Tool.objects.filter(pk=tool.pk).delete()

    view = build_decision_view(Call.objects.get(pk=call.pk), reader)

    assert (view.tool_what_to_check, view.kind_what_to_check) == ("", "check Pay")
    assert view.tool_what_it_does == ""
    assert view.argument_rows
    assert not any(row.is_main for row in view.argument_rows)


def tool_form(tool, **fields):
    return tool_form_data(sends_data_out="", **fields)


def test_a_writer_changes_the_text_of_a_reviewed_tool_and_it_stays_reviewed(client):
    tool = reviewed_tool(server="docs", name="search", sends_data_out=False)
    client.force_login(staff("writer", right_on=tool))
    url = reverse("admin:reststroke_tool_change", args=[tool.pk])

    response = post_page(client, url, tool_form(tool, what_to_check="Check the target"))

    assert response.status_code == 302
    tool = Tool.objects.get()
    assert tool.what_to_check == "Check the target"
    assert not tool.to_review
    assert not ToolMarkEntry.objects.exists()


def test_a_person_with_only_the_model_permission_cannot_change_the_text_of_a_tool(
    client,
):
    tool = reviewed_tool(server="docs", name="search", sends_data_out=False)
    client.force_login(staff("no_right"))
    url = reverse("admin:reststroke_tool_change", args=[tool.pk])

    response = post_page(client, url, tool_form(tool, what_to_check="Check the target"))

    assert response.status_code == 403
    assert Tool.objects.get().what_to_check == ""


def test_a_person_with_the_kind_permissions_changes_the_text_of_a_kind(client):
    kind = KindOfWork.objects.create(name="Pay")
    client.force_login(staff("keeper", codenames=("change_kindofwork",)))
    url = reverse("admin:reststroke_kindofwork_change", args=[kind.pk])

    response = client.post(url, {"name": "Pay", "what_to_check": "Check the amount"})

    assert response.status_code == 302
    kind.refresh_from_db()
    assert kind.what_to_check == "Check the amount"
