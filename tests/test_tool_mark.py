from datetime import timedelta

import pytest
from admin_pages import post_page
from django.db import DatabaseError
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from rules import rule_in_force, waiting_rule
from tools import person, staff, superuser, tool_form_data

from reststroke.models import Rule, Tool, ToolMarkEntry
from reststroke.utils.days import day_of


@pytest.fixture
def tool(db):
    return Tool.objects.create(server="docs", name="search", sends_data_out=False)


@pytest.fixture
def other_tool(db):
    return Tool.objects.create(server="web", name="fetch", sends_data_out=False)


@pytest.fixture
def writer(tool):
    return staff("writer", right_on=tool)


def _url(action, *args):
    return reverse(f"admin:reststroke_tool_{action}", args=args)


def _post(client, tool, mark, **changes):
    data = tool_form_data(**{"server": tool.server, "name": tool.name, **changes})
    if mark:
        data["sends_data_out"] = "on"
    return post_page(client, _url("change", tool.pk), data)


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
    no_right = staff("no_right")
    elsewhere = staff("elsewhere", right_on=other_tool)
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
    viewer = staff("viewer", codenames=("view_tool",), right_on=tool)
    client.force_login(viewer)
    assert _post(client, tool, True).status_code == 403
    tool.refresh_from_db()
    assert tool.sends_data_out is False
    assert not ToolMarkEntry.objects.exists()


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


@pytest.fixture
def marked(db):
    return Tool.objects.create(server="docs", name="search", sends_data_out=True)


def _days(count):
    return day_of(timezone.now()) + timedelta(days=count)


def _personal(tool, **text):
    rule = rule_in_force(tool, **text)
    rule.person = person("requester")
    rule.save(update_fields=["person"])
    return rule


@pytest.mark.parametrize(
    "make_rule",
    [
        pytest.param(lambda tool: rule_in_force(tool), id="for-everyone"),
        pytest.param(lambda tool: _personal(tool), id="personal"),
        pytest.param(
            lambda tool: rule_in_force(tool, start_date=_days(3)), id="starts-later"
        ),
        pytest.param(
            lambda tool: rule_in_force(tool, end_date=_days(0)), id="ends-today"
        ),
    ],
)
def test_a_writer_cannot_remove_the_mark_while_an_accept_rule_is_in_force(
    client, marked, make_rule
):
    make_rule(marked)
    client.force_login(staff("writer", right_on=marked))

    response = _post(client, marked, False)

    assert response.status_code == 200
    errors = response.context["adminform"].form.errors.as_data()["sends_data_out"]
    assert [error.code for error in errors] == ["superuser_only"]
    marked.refresh_from_db()
    assert marked.sends_data_out is True
    assert not ToolMarkEntry.objects.exists()


@pytest.mark.parametrize(
    "make_rule",
    [
        pytest.param(lambda tool: None, id="no-rule"),
        pytest.param(lambda tool: waiting_rule(tool), id="only-a-waiting-text"),
        pytest.param(
            lambda tool: rule_in_force(tool, mode=Rule.Mode.OBSERVATION),
            id="in-observation",
        ),
        pytest.param(lambda tool: rule_in_force(tool, end_date=_days(-1)), id="ended"),
        pytest.param(
            lambda tool: rule_in_force(tool, effect=Rule.Effect.REFUSE),
            id="not-an-accept-rule",
        ),
    ],
)
def test_a_writer_removes_the_mark_when_no_accept_rule_is_in_force(
    client, marked, make_rule
):
    make_rule(marked)
    writer = staff("writer", right_on=marked)
    client.force_login(writer)

    assert _post(client, marked, False).status_code == 302

    marked.refresh_from_db()
    assert marked.sends_data_out is False
    (entry,) = ToolMarkEntry.objects.all()
    assert (entry.actor, entry.sends_data_out) == (writer, False)


def test_a_rule_activated_after_the_page_was_shown_blocks_the_removal(client, marked):
    client.force_login(staff("writer", right_on=marked))
    assert client.get(_url("change", marked.pk)).status_code == 200

    rule_in_force(marked)

    response = _post(client, marked, False)

    assert response.status_code == 200
    assert list(response.context["adminform"].form.errors) == ["sends_data_out"]
    marked.refresh_from_db()
    assert marked.sends_data_out is True
    assert not ToolMarkEntry.objects.exists()


def test_a_superuser_removes_the_mark_while_an_accept_rule_is_in_force(client, marked):
    rule_in_force(marked)
    root = superuser("root")
    client.force_login(root)

    assert _post(client, marked, False).status_code == 302

    marked.refresh_from_db()
    assert marked.sends_data_out is False
    (entry,) = ToolMarkEntry.objects.all()
    assert (entry.actor, entry.sends_data_out) == (root, False)


@pytest.mark.parametrize("mark", [True, False], ids=["with-the-mark", "without-it"])
def test_a_writer_saves_the_other_fields_while_an_accept_rule_is_in_force(
    client, db, mark
):
    tool = Tool.objects.create(server="docs", name="search", sends_data_out=mark)
    rule_in_force(tool)
    client.force_login(staff("writer", right_on=tool))

    assert _post(client, tool, mark, what_to_check="Read the query").status_code == 302

    tool.refresh_from_db()
    assert (tool.sends_data_out, tool.what_to_check) == (mark, "Read the query")
    assert not ToolMarkEntry.objects.exists()
