import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import IntegrityError, transaction
from django.urls import reverse

from reststroke.models import DecisionRight, Tool


@pytest.fixture
def tool(db):
    return Tool.objects.create(server="docs", name="search")


@pytest.fixture
def group(db):
    return Group.objects.create(name="deciders")


@pytest.fixture
def add_url():
    return reverse("admin:reststroke_decisionright_add")


def test_a_superuser_gives_a_right_in_the_admin(admin_client, add_url, tool, group):
    response = admin_client.post(add_url, {"tool": tool.pk, "group": group.pk})
    assert response.status_code == 302
    assert DecisionRight.objects.filter(tool=tool, group=group).count() == 1


def test_a_staff_user_without_permission_cannot_give_a_right(
    client, add_url, tool, group
):
    staff = get_user_model().objects.create_user("staff", is_staff=True)
    client.force_login(staff)
    assert client.get(add_url).status_code == 403
    response = client.post(add_url, {"tool": tool.pk, "group": group.pk})
    assert response.status_code == 403
    assert not DecisionRight.objects.exists()


def test_a_right_keeps_its_server_tool_and_group_after_a_read(tool, group):
    right = DecisionRight.objects.create(tool=tool, group=group)
    stored = DecisionRight.objects.get(pk=right.pk)
    assert stored.tool.server == "docs"
    assert stored.tool.name == "search"
    assert stored.group == group
    assert str(stored) == "deciders: docs/search"


def test_a_group_has_one_right_per_tool(tool, group):
    DecisionRight.objects.create(tool=tool, group=group)
    with pytest.raises(IntegrityError), transaction.atomic():
        DecisionRight.objects.create(tool=tool, group=group)


def test_deleting_a_tool_deletes_its_rights(tool, group):
    DecisionRight.objects.create(tool=tool, group=group)
    tool.delete()
    assert not DecisionRight.objects.exists()


def test_deleting_a_group_deletes_its_rights(tool, group):
    DecisionRight.objects.create(tool=tool, group=group)
    group.delete()
    assert not DecisionRight.objects.exists()
