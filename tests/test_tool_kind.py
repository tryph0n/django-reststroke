"""A kind of work: the list of kinds, and the kind of a tool (#446)."""

import pytest
from django.urls import reverse
from tools import reviewed_tool, staff

from reststroke.models import KindOfWork, Tool, ToolMarkEntry

pytestmark = pytest.mark.django_db

KIND_PERMISSIONS = (
    "add_kindofwork",
    "change_kindofwork",
    "delete_kindofwork",
    "view_kindofwork",
)


@pytest.fixture(autouse=True)
def _english(settings):
    settings.LANGUAGE_CODE = "en"


@pytest.fixture
def tool():
    return reviewed_tool(server="docs", name="search", sends_data_out=False)


@pytest.fixture
def writer(tool):
    return staff("writer", right_on=tool)


def _tool_url(action, *args):
    return reverse(f"admin:reststroke_tool_{action}", args=args)


def _kind_url(action, *args):
    return reverse(f"admin:reststroke_kindofwork_{action}", args=args)


def _filter_block(page):
    return page.split('id="changelist-filter"', 1)[1]


def _set_kind(client, tool, kind):
    data = {"arguments": "{}", "approvals_needed": 1, "kind": kind.pk if kind else ""}
    return client.post(_tool_url("change", tool.pk), data)


def test_a_person_with_the_model_permissions_adds_renames_and_deletes_a_kind(client):
    client.force_login(staff("keeper", codenames=KIND_PERMISSIONS))

    assert client.post(_kind_url("add"), {"name": "Pay"}).status_code == 302
    kind = KindOfWork.objects.get()
    assert (
        client.post(_kind_url("change", kind.pk), {"name": "Pay out"}).status_code
        == 302
    )
    kind.refresh_from_db()
    assert kind.name == "Pay out"
    deleted = client.post(_kind_url("delete", kind.pk), {"post": "yes"})
    assert deleted.status_code == 302
    assert not KindOfWork.objects.exists()


@pytest.mark.parametrize("name", ["pay", "PAY", "Pay"])
def test_a_name_that_exists_ignoring_case_is_refused_with_a_message_that_says_so(
    client, name
):
    KindOfWork.objects.create(name="Pay")
    client.force_login(staff("keeper", codenames=KIND_PERMISSIONS))

    response = client.post(_kind_url("add"), {"name": name})

    assert response.status_code == 200
    assert "A kind of work with this name exists." in response.content.decode()
    assert KindOfWork.objects.count() == 1


def test_a_writer_sets_and_removes_the_kind_of_a_tool(client, writer, tool):
    kind = KindOfWork.objects.create(name="Fetch data")
    client.force_login(writer)

    assert _set_kind(client, tool, kind).status_code == 302
    tool.refresh_from_db()
    assert tool.kind == kind
    assert _set_kind(client, tool, None).status_code == 302
    tool.refresh_from_db()
    assert tool.kind is None
    assert not ToolMarkEntry.objects.exists()


def test_a_person_with_only_the_model_permission_cannot_change_the_kind(client, tool):
    kind = KindOfWork.objects.create(name="Fetch data")
    client.force_login(staff("no_right"))

    assert _set_kind(client, tool, kind).status_code == 403
    tool.refresh_from_db()
    assert tool.kind is None


def test_a_reviewed_tool_stays_reviewed_after_a_change_of_its_kind(
    client, writer, tool
):
    kind = KindOfWork.objects.create(name="Fetch data")
    client.force_login(writer)
    assert not tool.to_review

    _set_kind(client, tool, kind)

    tool = Tool.objects.get()
    assert tool.kind == kind
    assert not tool.to_review


def test_the_tool_list_shows_the_kind_and_its_filter_lists_the_tools_with_no_kind(
    client, writer, tool
):
    kind = KindOfWork.objects.create(name="Fetch data")
    reviewed_tool(server="web", name="fetch", sends_data_out=False, kind=kind)
    client.force_login(writer)

    everything = client.get(_tool_url("changelist")).content.decode()
    unsorted = client.get(_tool_url("changelist"), {"kind__isnull": "True"})

    assert "Fetch data" in everything
    assert "No kind" in _filter_block(everything)
    assert [row.name for row in unsorted.context["cl"].result_list] == ["search"]


def test_the_delete_of_a_kind_that_a_tool_has_is_refused_and_the_tool_keeps_it(
    client, tool
):
    kind = KindOfWork.objects.create(name="Fetch data")
    tool.kind = kind
    tool.save()
    client.force_login(staff("keeper", codenames=KIND_PERMISSIONS))

    response = client.post(_kind_url("delete", kind.pk), {"post": "yes"})

    assert response.status_code == 200
    assert "docs/search" in str(response.context["protected"])
    tool.refresh_from_db()
    assert tool.kind == kind


def test_a_french_request_shows_the_kind_texts_in_french(client, writer, settings):
    KindOfWork.objects.create(name="Fetch data")
    settings.LANGUAGE_CODE = "fr"
    client.force_login(writer)

    page = client.get(_tool_url("changelist")).content.decode()

    assert "type de travail" in page
    assert "Sans type de travail" in _filter_block(page)
