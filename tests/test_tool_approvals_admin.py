import pytest
from admin_pages import post_page
from django.urls import reverse
from tools import reviewed_tool, staff, superuser, tool_form_data

from reststroke.models import Tool, ToolApprovalsEntry

pytestmark = pytest.mark.django_db


@pytest.fixture
def tool():
    return reviewed_tool(
        server="docs", name="search", sends_data_out=False, approvals_needed=2
    )


def post(client, tool, number):
    return post_page(
        client,
        reverse("admin:reststroke_tool_change", args=[tool.pk]),
        tool_form_data(approvals_needed=number),
    )


def number_of(tool):
    return Tool.objects.get(pk=tool.pk).approvals_needed


def test_the_admin_refuses_a_number_below_one(client, tool):
    client.force_login(superuser("root"))

    response = post(client, tool, "0")

    assert response.status_code == 200
    assert list(response.context["adminform"].form.errors) == ["approvals_needed"]
    assert number_of(tool) == 2
    assert not ToolApprovalsEntry.objects.exists()


def test_a_writer_raises_the_number_and_cannot_lower_it(client, tool):
    writer = staff("writer", right_on=tool)
    client.force_login(writer)

    assert post(client, tool, "3").status_code == 302
    assert number_of(tool) == 3

    response = post(client, tool, "1")

    assert response.status_code == 200
    assert number_of(tool) == 3
    assert [
        (entry.actor, entry.approvals_needed)
        for entry in ToolApprovalsEntry.objects.all()
    ] == [(writer, 3)]


def test_a_superuser_lowers_the_number_and_the_entry_names_the_tool(client, tool):
    root = superuser("root")
    client.force_login(root)

    assert post(client, tool, "1").status_code == 302

    assert number_of(tool) == 1
    entry = ToolApprovalsEntry.objects.get()
    assert (entry.actor, entry.approvals_needed) == (root, 1)
    assert (entry.tool, entry.server_name, entry.tool_name) == (tool, "docs", "search")


def test_a_save_that_keeps_the_number_writes_no_entry(client, tool):
    client.force_login(staff("writer", right_on=tool))

    assert post(client, tool, "2").status_code == 302

    assert not ToolApprovalsEntry.objects.exists()
