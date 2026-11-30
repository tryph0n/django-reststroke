import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db import DatabaseError
from django.db.models import ProtectedError
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from reststroke.models import RuleRight, Tool, ToolMarkEntry


@pytest.fixture
def tool(db):
    return Tool.objects.create(server="docs", name="search", sends_data_out=False)


@pytest.fixture
def other_tool(db):
    return Tool.objects.create(server="web", name="fetch", sends_data_out=False)


def _staff(name, codenames=("change_tool", "view_tool"), right_on=None):
    user = get_user_model().objects.create_user(name, is_staff=True)
    user.user_permissions.set(
        Permission.objects.filter(
            codename__in=codenames, content_type__app_label="reststroke"
        )
    )
    if right_on is not None:
        group = Group.objects.create(name=f"{name}-group")
        RuleRight.objects.create(tool=right_on, group=group)
        user.groups.add(group)
    return user


@pytest.fixture
def writer(tool):
    return _staff("writer", right_on=tool)


def _url(action, *args):
    return reverse(f"admin:reststroke_tool_{action}", args=args)


def _post(client, tool, mark, **changes):
    data = {
        "server": tool.server,
        "name": tool.name,
        "arguments": "{}",
        **changes,
    }
    if mark:
        data["sends_data_out"] = "on"
    return client.post(_url("change", tool.pk), data)


def test_a_writer_sets_and_removes_the_mark_and_the_audit_records_it(
    client, writer, tool
):
    client.force_login(writer)
    before = timezone.now()
    assert _post(client, tool, True).status_code == 302
    middle = timezone.now()
    assert _post(client, tool, False).status_code == 302
    after = timezone.now()

    tool.refresh_from_db()
    assert tool.sends_data_out is False
    first, second = ToolMarkEntry.objects.all()
    assert (first.actor, first.sends_data_out) == (writer, True)
    assert (second.actor, second.sends_data_out) == (writer, False)
    for entry in (first, second):
        assert (entry.tool, entry.server_name, entry.tool_name) == (
            tool,
            "docs",
            "search",
        )
    assert before <= first.created_at <= middle <= second.created_at <= after


def test_without_the_right_the_mark_cannot_be_set_or_removed(client, tool, other_tool):
    no_right = _staff("no_right")
    elsewhere = _staff("elsewhere", right_on=other_tool)
    for user in (no_right, elsewhere):
        client.force_login(user)
        assert client.get(_url("change", tool.pk)).status_code == 200
        assert _post(client, tool, True).status_code == 403
    tool.refresh_from_db()
    assert tool.sends_data_out is False
    assert not ToolMarkEntry.objects.exists()


def test_the_right_to_write_rules_is_not_enough_without_the_model_permission_for_the_mark(
    client, tool
):
    viewer = _staff("viewer", codenames=("view_tool",), right_on=tool)
    client.force_login(viewer)
    assert _post(client, tool, True).status_code == 403
    tool.refresh_from_db()
    assert tool.sends_data_out is False
    assert not ToolMarkEntry.objects.exists()


def test_a_superuser_sets_the_mark_on_any_tool(admin_client, tool):
    assert _post(admin_client, tool, True).status_code == 302
    tool.refresh_from_db()
    assert tool.sends_data_out is True
    assert ToolMarkEntry.objects.count() == 1


def test_the_tool_admin_does_not_change_the_server_or_the_name(client, writer, tool):
    client.force_login(writer)
    response = _post(client, tool, True, server="other", name="renamed")
    assert response.status_code == 302
    tool.refresh_from_db()
    assert (tool.server, tool.name, tool.arguments) == ("docs", "search", {})
    assert tool.sends_data_out is True


def test_the_tool_admin_cannot_add_or_delete_a_tool(admin_client, tool):
    assert admin_client.get(_url("add")).status_code == 403
    assert admin_client.get(_url("delete", tool.pk)).status_code == 403
    assert (
        admin_client.post(_url("delete", tool.pk), {"post": "yes"}).status_code == 403
    )
    response = admin_client.get(_url("changelist"))
    assert response.status_code == 200
    assert "delete_selected" not in response.content.decode()
    assert Tool.objects.filter(pk=tool.pk).exists()


def test_saving_without_a_change_writes_no_entry(client, writer, tool):
    client.force_login(writer)
    assert _post(client, tool, False).status_code == 302
    assert not ToolMarkEntry.objects.exists()


def test_an_entry_failure_cancels_the_mark_change(writer, tool, monkeypatch):
    def failing(self, *args, **kwargs):
        raise DatabaseError("entry refused")

    monkeypatch.setattr(ToolMarkEntry, "save", failing)
    client = Client(raise_request_exception=False)
    client.force_login(writer)

    assert _post(client, tool, True).status_code == 500

    tool.refresh_from_db()
    assert tool.sends_data_out is False
    assert not ToolMarkEntry.objects.exists()


def test_deleting_a_tool_keeps_its_mark_entries(writer, tool):
    entry = ToolMarkEntry.objects.create(
        tool=tool,
        server_name="docs",
        tool_name="search",
        actor=writer,
        sends_data_out=True,
    )
    tool.delete()
    entry.refresh_from_db()
    assert entry.tool is None
    assert (entry.server_name, entry.tool_name) == ("docs", "search")


def test_a_user_cited_by_a_mark_entry_cannot_be_deleted(writer, tool):
    ToolMarkEntry.objects.create(
        tool=tool,
        server_name="docs",
        tool_name="search",
        actor=writer,
        sends_data_out=True,
    )
    with pytest.raises(ProtectedError):
        writer.delete()
