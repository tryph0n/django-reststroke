import pytest
from admin_decisions_helpers import arrive
from requesters import make_known
from tools import allow_decisions, search_tool, staff


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    return make_known(tool, call_right=False)


@pytest.fixture
def decider(tool):
    user = staff("decider", ("view_call",))
    allow_decisions(user, tool)
    return user


@pytest.fixture
def viewer():
    return staff("viewer", ("view_call",))


@pytest.fixture
def call(known):
    return arrive(known)
