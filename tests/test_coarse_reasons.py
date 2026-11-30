import pytest
from agents import agent_key, make_agent
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import override_settings
from django.urls import reverse
from requesters import make_requester
from tools import reviewed_tool

from reststroke.arrivals import COARSE_CODES, NOT_ALLOWED, public_reason
from reststroke.decisions import decide
from reststroke.models import (
    Agent,
    Call,
    CallRight,
    Decision,
    DecisionRight,
    OwnCallRight,
)

pytestmark = pytest.mark.django_db

BODY = {
    "agent_key": agent_key("assistant"),
    "requester": "requester",
    "server": "docs",
    "tool": "search",
    "arguments": {"query": "arguments-7f3a"},
    "session_reference": "session-1",
    "origin_reference": "origin-1",
}


@pytest.fixture
def tool():
    make_agent()
    return reviewed_tool(
        server="docs", name="search", sends_data_out=False, arguments=OPEN
    )


def arrive(gate):
    response = gate.post(
        reverse("reststroke:arrival"), BODY, content_type="application/json"
    )
    assert response.status_code == 201
    return response.json(), Call.objects.get(pk=response.json()["call"])


def later(gate, call):
    return gate.get(reverse("reststroke:answer", args=[call.pk])).json()


def refused_body(call):
    return {"call": str(call.pk), "answer": "no", "reason": NOT_ALLOWED}


def test_the_codes_about_a_named_person_become_one_and_the_others_stay():
    assert len(COARSE_CODES) == 8
    assert {public_reason(code, None) for code in COARSE_CODES} == {NOT_ALLOWED}
    for code in ("tool_removed", "refused_by_rule", "deadline_passed", "wrong_type"):
        assert public_reason(code, None) == code
    assert public_reason("target_not_found", None) == "target_not_visible"


@pytest.mark.parametrize("active", [False, True], ids=["inactive", "limit"])
@override_settings(RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT=0)
def test_a_refusal_at_entry_gives_the_gate_the_coarse_code(gate, tool, active):
    requester = get_user_model().objects.create_user("requester")
    requester.is_active = active
    requester.save()
    precise = "daily_limit_reached" if active else "inactive_requester"

    body, call = arrive(gate)

    assert body == refused_body(call)
    assert later(gate, call) == body
    assert call.audit_entries.get().reason_code == precise


def lose_call_right(tool, requester, acceptor):
    CallRight.objects.filter(tool=tool).delete()


def deactivate(tool, requester, acceptor):
    get_user_model().objects.filter(pk=requester.pk).update(is_active=False)


def lose_decision_right(tool, requester, acceptor):
    DecisionRight.objects.filter(tool=tool).delete()


def reserve_own_calls(tool, requester, acceptor):
    OwnCallRight.objects.create(tool=tool, group=Group.objects.create(name="own"))


def above_rights(tool, requester, acceptor):
    Call.objects.filter(requester=requester).update(rights_class=Call.RightsClass.ABOVE)


def leave_the_list_unseen(tool, requester, acceptor):
    """Remove the requester from the list by a write that sends no signal."""
    Agent.requesters.through.objects.filter(user=requester).delete()


def leave_the_list_and_lose_the_tool(tool, requester, acceptor):
    leave_the_list_unseen(tool, requester, acceptor)
    tool.delete()


@pytest.mark.parametrize(
    ("change", "code", "own_call"),
    [
        (leave_the_list_unseen, "requester_left_list", False),
        (leave_the_list_and_lose_the_tool, "requester_left_list", False),
        (deactivate, "inactive_requester", False),
        (lose_call_right, "requester_right_lost", False),
        (lose_decision_right, "no_right_to_decide", False),
        (reserve_own_calls, "own_call_reserved", True),
        (above_rights, "own_call_above_rights", True),
    ],
)
def test_a_refusal_at_the_forward_gives_the_gate_the_coarse_code(
    gate, tool, change, code, own_call
):
    requester = make_requester(tool)
    group = Group.objects.create(name="deciders")
    DecisionRight.objects.create(tool=tool, group=group)
    acceptor = requester if own_call else get_user_model().objects.create_user("other")
    acceptor.groups.add(group)
    _, call = arrive(gate)
    decide(call, acceptor, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)
    change(tool, requester, acceptor)

    response = gate.post(
        reverse("reststroke:forward", args=[call.pk]),
        {},
        content_type="application/json",
    )

    assert response.json() == refused_body(call)
    assert later(gate, call) == refused_body(call)
    assert call.audit_entries.order_by("pk").last().reason_code == code
