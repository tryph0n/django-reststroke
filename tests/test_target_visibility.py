import pytest
from agents import agent_key, make_agent
from django.test import override_settings
from django.urls import reverse
from gate_keys import gate_client
from requesters import make_requester
from tools import reviewed_tool

from reststroke.calls.arrivals import receive_call
from reststroke.models import Tool
from reststroke.rights import (
    TARGET_NOT_DECLARED,
    TARGET_NOT_FOUND,
    TARGET_NOT_VISIBLE,
    target_refusal,
)
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

DECLARATION = {
    "record": {"type": "string", "target": True},
    "note": {"type": "string", "required": False},
}
SEEN = []


def sees_only_known(user, target):
    SEEN.append((user.get_username(), target))
    return {"known": True, "hidden": False}.get(target)


@pytest.fixture
def tool():
    make_agent()
    return reviewed_tool(
        server="docs", name="read", sends_data_out=False, arguments=DECLARATION
    )


def arrive(arguments):
    return receive_call(
        agent_key=agent_key("assistant"),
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
    assert call.audit_entries.get().reason_code == TARGET_NOT_DECLARED
    body = gate_client().get(reverse("reststroke:answer", args=[call.pk])).json()
    assert body == {"call": str(call.pk), "answer": "no", "reason": TARGET_NOT_VISIBLE}


@override_settings(
    RESTSTROKE_TARGET_VISIBILITY={"docs/read": f"{__name__}.sees_only_known"}
)
def test_the_function_of_the_host_gets_the_requester_and_the_target(tool):
    requester = make_requester(tool)
    SEEN.clear()

    assert arrive({"record": "known"}).status != CallStatus.REFUSED
    assert target_refusal(requester, tool, {"record": "known"}) is None
    assert target_refusal(requester, tool, {"record": "hidden"}) == TARGET_NOT_VISIBLE
    assert target_refusal(requester, tool, {"record": "gone"}) == TARGET_NOT_FOUND
    tool.arguments = {"record": {**DECLARATION["record"], "required": False}}
    assert target_refusal(requester, tool, {}) is None
    assert SEEN == [("requester", t) for t in ("known", "known", "hidden", "gone")]


@pytest.mark.parametrize(
    "declared", [{"type": "integer", "target": True}, {"type": "string", "target": 1}]
)
def test_a_broken_target_declaration_refuses_the_call(tool, declared):
    # The save refuses a broken declaration (#187); a bulk update skips it.
    Tool.objects.filter(pk=tool.pk).update(arguments={"record": declared})
    make_requester(tool)

    call = arrive({"record": "known"})

    assert call.audit_entries.get().reason_code == "unknown_type"

    optional = {"record": {**declared, "required": False}}
    Tool.objects.filter(pk=tool.pk).update(arguments=optional)
    assert arrive({}).status != CallStatus.REFUSED
