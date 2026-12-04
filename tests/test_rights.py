import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.urls import reverse

from reststroke.models import DecisionRight, Tool
from reststroke.rights import can_decide_any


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


@pytest.mark.parametrize(
    ("who", "may"),
    [
        ("superuser", True),
        ("member", True),
        ("no_right", False),
        ("inactive_superuser", False),
        ("inactive_member", False),
    ],
)
def test_a_person_may_decide_some_tool_only_when_active_with_a_right(
    tool, group, who, may
):
    user = get_user_model().objects.create_user(
        who,
        is_superuser=who.endswith("superuser"),
        is_active=not who.startswith("inactive"),
    )
    if who.endswith("member"):
        DecisionRight.objects.create(tool=tool, group=group)
        user.groups.add(group)

    assert can_decide_any(user) is may
