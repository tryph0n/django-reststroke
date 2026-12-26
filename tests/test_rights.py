import pytest
from django.contrib.auth.models import Group
from tools import person

from reststroke.models import DecisionRight, Tool
from reststroke.rights import can_decide_any


@pytest.fixture
def tool(db):
    return Tool.objects.create(server="docs", name="search")


@pytest.fixture
def group(db):
    return Group.objects.create(name="deciders")


@pytest.mark.parametrize(
    ("who", "may"),
    [
        ("superuser", True),
        ("member", True),
        ("no_right", False),
        ("inactive_superuser", False),
    ],
)
def test_a_person_may_decide_some_tool_only_when_active_with_a_right(
    tool, group, who, may
):
    user = person(
        who,
        is_superuser=who.endswith("superuser"),
        is_active=not who.startswith("inactive"),
    )
    if who.endswith("member"):
        DecisionRight.objects.create(tool=tool, group=group)
        user.groups.add(group)

    assert can_decide_any(user) is may
