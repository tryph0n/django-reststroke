import pytest
from admin_decisions_helpers import arrive
from requesters import make_known
from sign_in_recipe import apply_recipe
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
    return arrive()


@pytest.fixture
def recipe(tmp_path, monkeypatch):
    """Bind the whole admin as step 6 of the sign-in ways page does."""
    with apply_recipe(tmp_path, monkeypatch):
        yield
