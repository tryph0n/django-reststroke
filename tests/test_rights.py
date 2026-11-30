import pytest
from django.contrib.auth.models import Group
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
