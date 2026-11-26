import pytest
from django.test import override_settings
from requesters import make_requester

from reststroke.arrivals import TARGET_NOT_VISIBLE, receive_call
from reststroke.models import Agent, Tool
from reststroke.rights import can_see_target
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

DECLARATION = {
    "record": {"type": "string", "target": True},
    "note": {"type": "string", "required": False},
}
SEEN = []


def sees_only_known(user, target):
    SEEN.append((user.username, target))
    return target == "known"


@pytest.fixture
def tool():
    Agent.objects.create(name="assistant")
    return Tool.objects.create(
        server="docs", name="read", sends_data_out=False, arguments=DECLARATION
    )


def arrive(arguments):
    return receive_call(
        agent="assistant",
        requester="requester",
        server="docs",
        tool="read",
        session_reference="session-1",
        origin_reference="origin-1",
        arguments=arguments,
    )


def test_a_tool_with_no_function_refuses_a_call_that_names_a_record(tool):
    make_requester(tool)

    call = arrive({"record": "known"})

    assert call.status == CallStatus.REFUSED
    assert call.audit_entries.get().reason_code == TARGET_NOT_VISIBLE


@override_settings(
    RESTSTROKE_TARGET_VISIBILITY={"docs/read": f"{__name__}.sees_only_known"}
)
def test_the_function_of_the_host_gets_the_requester_and_the_target(tool):
    requester = make_requester(tool)
    SEEN.clear()

    assert arrive({"record": "known"}).status != CallStatus.REFUSED
    assert can_see_target(requester, tool, {"record": "known"})
    assert not can_see_target(requester, tool, {"record": "other"})
    assert can_see_target(requester, tool, {"note": "no record"})
    assert SEEN == [("requester", "known")] * 2 + [("requester", "other")]


@pytest.mark.parametrize(
    "declared", [{"type": "integer", "target": True}, {"type": "string", "target": 1}]
)
def test_a_broken_target_declaration_refuses_the_call(tool, declared):
    tool.arguments = {"record": declared}
    tool.save()
    make_requester(tool)

    call = arrive({"record": "known"})

    assert call.audit_entries.get().reason_code == "unknown_type"
