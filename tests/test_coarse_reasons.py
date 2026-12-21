import pytest
from agents import make_agent
from arrival_requests import arrival_answer, change_arguments, get_answer, post_forward
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from requesters import make_requester
from tools import allow_decisions, person, search_tool

from reststroke.calls.arrivals import COARSE_CODES, public_reason
from reststroke.calls.decisions import decide
from reststroke.models import (
    Agent,
    Call,
    CallRight,
    Decision,
    DecisionRight,
    OwnCallRight,
)
from reststroke.utils.codes import NOT_ALLOWED

pytestmark = pytest.mark.django_db


@pytest.fixture
def tool():
    make_agent()
    return search_tool()


def arrive(gate):
    body = arrival_answer(gate)
    return body, Call.objects.get(pk=body["call"])


def refused_body(call, reason=NOT_ALLOWED):
    return {"call": str(call.pk), "answer": "no", "reason": reason}


def accept(call, acceptor):
    decide(call, acceptor, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)


def leave_and_come_back(gate, call, who):
    """Return the later answer of the call, then the one after ``who`` leaves
    the list of the agent, then the one after ``who`` is listed again."""
    agent = Agent.objects.get()
    answers = [get_answer(call.pk, gate).json()]
    agent.requesters.remove(who)
    answers.append(get_answer(call.pk, gate).json())
    agent.requesters.add(who)
    answers.append(get_answer(call.pk, gate).json())
    return answers


def test_the_codes_about_a_named_person_become_one_and_the_others_stay():
    assert {public_reason(code, None) for code in COARSE_CODES} == {NOT_ALLOWED}
    for code in ("tool_removed", "refused_by_rule", "deadline_passed", "wrong_type"):
        assert public_reason(code, None) == code
    assert public_reason("target_not_found", None) == "target_not_visible"


def inactive(tool, settings):
    return person("requester", is_active=False)


def above_a_daily_limit_of_zero(tool, settings):
    settings.RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT = 0
    return person("requester")


@pytest.mark.parametrize(
    ("make", "code"),
    [
        (inactive, "inactive_requester"),
        (above_a_daily_limit_of_zero, "daily_limit_reached"),
    ],
)
def test_a_refusal_at_entry_gives_the_stored_code_while_the_list_names_the_requester(
    gate, tool, settings, make, code
):
    requester = make(tool, settings)

    body, call = arrive(gate)
    answers = [body, *leave_and_come_back(gate, call, requester)]

    assert answers == [
        refused_body(call, code),
        refused_body(call, code),
        refused_body(call, NOT_ALLOWED),
        refused_body(call, code),
    ]
    assert call.audit_entries.get().reason_code == code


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


@pytest.mark.parametrize(
    ("change", "code", "own_call", "about"),
    [
        (deactivate, "inactive_requester", False, "requester"),
        (lose_call_right, "requester_right_lost", False, "requester"),
        (lose_decision_right, "no_right_to_decide", False, "acceptor"),
        (reserve_own_calls, "own_call_reserved", True, "requester"),
        (above_rights, "own_call_above_rights", True, "requester"),
    ],
)
def test_a_refusal_at_the_forward_gives_the_stored_code_while_the_list_names_the_person(
    gate, tool, change, code, own_call, about
):
    requester = make_requester(tool)
    acceptor = requester if own_call else person("other")
    allow_decisions(acceptor, tool)
    _, call = arrive(gate)
    accept(call, acceptor)
    change(tool, requester, acceptor)
    who = {"requester": requester, "acceptor": acceptor}[about]

    body = post_forward(call.pk, gate).json()
    answers = [body, *leave_and_come_back(gate, call, who)]

    assert answers == [
        refused_body(call, code),
        refused_body(call, code),
        refused_body(call, NOT_ALLOWED),
        refused_body(call, code),
    ]
    assert call.audit_entries.order_by("pk").last().reason_code == code


def arrive_outside_the_list(gate, tool, requester):
    Agent.requesters.through.objects.filter(user=requester).delete()
    return arrive(gate)


def leave_the_list_unseen(gate, tool, requester):
    """Remove the requester from the list by a write that sends no signal,
    after the acceptance, and post the forward."""
    _, call = arrive(gate)
    accept(call, person("other", tool))
    Agent.requesters.through.objects.filter(user=requester).delete()
    return post_forward(call.pk, gate).json(), call


def leave_the_list_and_lose_the_tool(gate, tool, requester):
    _, call = arrive(gate)
    accept(call, person("other", tool))
    Agent.requesters.through.objects.filter(user=requester).delete()
    tool.delete()
    return post_forward(call.pk, gate).json(), call


@pytest.mark.parametrize(
    ("refuse", "code"),
    [
        (arrive_outside_the_list, "requester_not_allowed"),
        (leave_the_list_unseen, "requester_left_list"),
        (leave_the_list_and_lose_the_tool, "requester_left_list"),
    ],
)
def test_a_requester_outside_the_list_gets_not_allowed_and_the_code_once_listed_again(
    gate, tool, refuse, code
):
    requester = make_requester(tool)
    agent = Agent.objects.get()

    body, call = refuse(gate, tool, requester)
    answers = [body, get_answer(call.pk, gate).json()]
    agent.requesters.add(requester)
    answers.append(get_answer(call.pk, gate).json())
    agent.requesters.remove(requester)
    answers.append(get_answer(call.pk, gate).json())

    assert answers == [
        refused_body(call, NOT_ALLOWED),
        refused_body(call, NOT_ALLOWED),
        refused_body(call, code),
        refused_body(call, NOT_ALLOWED),
    ]
    assert call.audit_entries.order_by("pk").last().reason_code == code


@pytest.mark.parametrize(
    ("change", "code", "about"),
    [
        (lose_call_right, "requester_right_lost", "requester"),
        (lose_decision_right, "no_right_to_decide", "acceptor"),
    ],
)
def test_a_person_listed_only_through_a_group_gets_the_stored_code(
    gate, tool, change, code, about
):
    requester = make_requester(tool)
    acceptor = person("other", tool)
    who = {"requester": requester, "acceptor": acceptor}[about]
    listed = Group.objects.create(name="listed")
    Agent.objects.get().requester_groups.add(listed)
    who.groups.add(listed)
    Agent.requesters.through.objects.filter(user=who).delete()
    _, call = arrive(gate)
    accept(call, acceptor)
    change(tool, requester, acceptor)

    answers = [post_forward(call.pk, gate).json()]
    who.groups.remove(listed)
    answers.append(get_answer(call.pk, gate).json())
    who.groups.add(listed)
    answers.append(get_answer(call.pk, gate).json())

    assert answers == [
        refused_body(call, code),
        refused_body(call, NOT_ALLOWED),
        refused_body(call, code),
    ]


def test_no_right_to_decide_stays_when_only_the_requester_leaves_the_list(gate, tool):
    requester = make_requester(tool)
    _, call = arrive(gate)
    accept(call, person("other", tool))
    DecisionRight.objects.filter(tool=tool).delete()
    post_forward(call.pk, gate)

    Agent.objects.get().requesters.remove(requester)

    assert get_answer(call.pk, gate).json() == refused_body(call, "no_right_to_decide")


def test_no_right_to_decide_follows_the_person_of_the_last_acceptance(gate, tool):
    make_requester(tool)
    first, last = person("first", tool), person("last", tool)
    _, call = arrive(gate)
    accept(call, first)
    arguments = call.arguments
    change_arguments(call)
    assert post_forward(call.pk, gate).json()["answer"] == "pending"
    change_arguments(call, arguments)
    accept(call, last)
    DecisionRight.objects.filter(tool=tool).delete()
    post_forward(call.pk, gate)

    Agent.objects.get().requesters.remove(last)

    assert get_answer(call.pk, gate).json() == refused_body(call, NOT_ALLOWED)
    assert call.audit_entries.order_by("pk").last().reason_code == "no_right_to_decide"
    assert [
        d.decided_by.get_username() for d in call.decisions.select_related("decided_by")
    ] == [
        "first",
        "last",
    ]


def test_no_right_to_decide_stays_only_while_the_list_names_each_person_who_accepted(
    gate, tool
):
    make_requester(tool)
    first, second = person("first", tool), person("second", tool)
    _, call = arrive(gate)
    Call.objects.filter(pk=call.pk).update(approvals_needed=2)
    call.refresh_from_db()
    accept(call, first)
    accept(call, second)
    DecisionRight.objects.filter(tool=tool).delete()
    post_forward(call.pk, gate)
    Agent.objects.get().requesters.add(first, second)

    answers = leave_and_come_back(gate, call, first)

    assert answers == [
        refused_body(call, "no_right_to_decide"),
        refused_body(call, NOT_ALLOWED),
        refused_body(call, "no_right_to_decide"),
    ]
