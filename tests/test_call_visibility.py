import pytest
from django.contrib.auth import get_user_model
from inbox_helpers import arrive
from requesters import make_known
from tools import person, search_tool, staff

from reststroke.models import Call, Tool
from reststroke.rights import call_visibility

pytestmark = pytest.mark.django_db


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    return make_known(tool, call_right=False)


def superuser(tool, known):
    return person("super", is_superuser=True)


def member(tool, known):
    return person("member", tool)


def the_requester(tool, known):
    return known


def staff_with_view_call(tool, known):
    return staff("viewer", ("view_call",))


def view_call_but_not_staff(tool, known):
    user = staff("viewer", ("view_call",))
    get_user_model().objects.filter(pk=user.pk).update(is_staff=False)
    return get_user_model().objects.get(pk=user.pk)


def staff_with_change_call(tool, known):
    return staff("changer", ("change_call",))


def staff_without_view_call(tool, known):
    return staff("viewer", ("view_tool",))


@pytest.mark.parametrize(
    ("make_reader", "sees"),
    [
        (superuser, True),
        (member, True),
        (the_requester, True),
        (staff_with_view_call, True),
        (view_call_but_not_staff, False),
        (staff_with_change_call, True),
        (staff_without_view_call, False),
    ],
    ids=lambda case: getattr(case, "__name__", None),
)
def test_the_rule_of_the_rows_follows_the_routes_that_open_a_call(
    known, tool, make_reader, sees
):
    reader = make_reader(tool, known)
    call = arrive()

    assert call_visibility(reader)(call) is sees


def test_an_inactive_person_who_could_otherwise_see_a_call_sees_none(known, tool):
    reader = person("super", is_superuser=True, is_active=False)
    call = arrive()

    assert call_visibility(reader)(call) is False


def test_an_active_superuser_who_is_not_staff_does_not_see_a_call_of_a_removed_tool(
    known, tool
):
    reader = person("super", is_superuser=True)
    call = arrive()
    Tool.objects.filter(pk=tool.pk).delete()

    assert call_visibility(reader)(Call.objects.get(pk=call.pk)) is False


def test_a_staff_person_with_view_call_sees_a_call_of_a_removed_tool(known, tool):
    reader = staff("viewer", ("view_call",))
    call = arrive()
    Tool.objects.filter(pk=tool.pk).delete()

    assert call_visibility(reader)(Call.objects.get(pk=call.pk)) is True
