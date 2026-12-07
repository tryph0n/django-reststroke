import pytest
from admin_decisions_helpers import arrive
from agents import make_agent
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from tools import reviewed_tool, staff

from reststroke.models import DecisionRight


@pytest.fixture
def tool():
    return reviewed_tool(
        server="docs", name="search", sends_data_out=False, arguments=OPEN
    )


@pytest.fixture
def known(tool):
    make_agent()
    return get_user_model().objects.create_user("requester")


@pytest.fixture
def decider(tool):
    user = staff("decider", ("view_call",))
    group = Group.objects.create(name="deciders")
    DecisionRight.objects.create(tool=tool, group=group)
    user.groups.add(group)
    return user


@pytest.fixture
def viewer():
    return staff("viewer", ("view_call",))


@pytest.fixture
def call(known):
    return arrive(known)
