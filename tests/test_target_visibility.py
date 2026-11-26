import pytest
from django.test import Client, override_settings
from django.urls import reverse
from requesters import make_requester

from reststroke.arrivals import receive_call
from reststroke.models import Agent, Tool
from reststroke.rights import (
    TARGET_NOT_DECLARED,
    TARGET_NOT_FOUND,
    TARGET_NOT_VISIBLE,
    public_reason,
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
    SEEN.append((user.username, target))
    return {"known": True, "hidden": False}.get(target)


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
    assert call.audit_entries.get().reason_code == TARGET_NOT_DECLARED
    body = Client().get(reverse("reststroke:answer", args=[call.pk])).json()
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
    assert target_refusal(requester, tool, {"note": "no record"}) is None
    assert SEEN == [("requester", t) for t in ("known", "known", "hidden", "gone")]


def test_the_gate_gets_one_reason_for_the_three_target_codes():
    codes = (TARGET_NOT_VISIBLE, TARGET_NOT_FOUND, TARGET_NOT_DECLARED)
    assert {public_reason(code) for code in codes} == {TARGET_NOT_VISIBLE}
    assert public_reason("wrong_type") == "wrong_type"


@pytest.mark.parametrize(
    "declared", [{"type": "integer", "target": True}, {"type": "string", "target": 1}]
)
def test_a_broken_target_declaration_refuses_the_call(tool, declared):
    tool.arguments = {"record": declared}
    tool.save()
    make_requester(tool)

    call = arrive({"record": "known"})

    assert call.audit_entries.get().reason_code == "unknown_type"
