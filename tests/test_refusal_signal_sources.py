"""The signal call_refused, sent by each refusal other than the deadline (#501)."""

from datetime import timedelta

import pytest
from arrival_requests import (
    arrival_answer,
    change_field,
    post_arrival,
    post_forward,
)
from django.db import transaction
from django.utils import timezone
from requesters import make_known
from rules import rule_in_force
from tools import person, search_tool

from reststroke.calls.decisions import (
    REFUSED_BY_PERSON,
    DecisionRefused,
    decide,
)
from reststroke.models import Agent, Call, CallRight, Decision, Rule
from reststroke.signals import call_refused
from reststroke.statuses import (
    AGENT_DISABLED,
    AGENT_KEY_CHANGED,
    REQUESTER_LEFT_LIST,
    CallStatus,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def requester(tool):
    return make_known(tool)


@pytest.fixture
def decider(tool):
    return person("decider", tool)


@pytest.fixture
def received():
    """Record the values of each ``call_refused`` that a receiver gets."""
    got = []

    def receiver(sender, **values):
        got.append(values)

    call_refused.connect(receiver, weak=False)
    yield got
    call_refused.disconnect(receiver)


@pytest.fixture
def commit(django_capture_on_commit_callbacks):
    """Run each callback of a commit that the block of the test makes."""
    return lambda: django_capture_on_commit_callbacks(execute=True)


def codes(received):
    return [(got["call_id"], got["code"]) for got in received]


def waiting_call(**changes):
    return Call.objects.get(pk=arrival_answer(**changes)["call"])


def test_a_call_refused_at_entry_by_the_state_of_the_requester_sends_its_stored_code(
    gate, requester, received, commit
):
    requester.is_active = False
    requester.save()

    with commit():
        body = arrival_answer(gate)

    assert body["answer"] == "no"
    assert codes(received) == [(body["call"], "inactive_requester")]
    assert (received[0]["server"], received[0]["tool"]) == ("docs", "search")


def test_a_call_of_a_requester_outside_the_list_sends_the_stored_code_not_the_gate_code(
    gate, requester, received, commit
):
    Agent.objects.get().requesters.clear()

    with commit():
        body = arrival_answer(gate)

    assert body["reason"] == "not_allowed"
    assert codes(received) == [(body["call"], "requester_not_allowed")]


def test_a_call_to_an_unknown_tool_sends_the_names_the_agent_gave(
    gate, requester, received, commit
):
    Agent.objects.get().requesters.clear()

    with commit():
        body = arrival_answer(gate, tool="not-a-tool", server="elsewhere")

    assert received == [
        {
            "signal": call_refused,
            "call_id": body["call"],
            "server": "elsewhere",
            "tool": "not-a-tool",
            "code": "requester_not_allowed",
        }
    ]


def test_a_call_that_a_rule_refuses_sends_refused_by_rule(
    gate, tool, requester, received, commit
):
    rule_in_force(tool, Rule.Effect.REFUSE)

    with commit():
        body = arrival_answer(gate)

    assert codes(received) == [(body["call"], "refused_by_rule")]


def test_a_call_that_waits_or_that_a_rule_accepts_sends_no_refusal(
    gate, tool, requester, received, commit
):
    with commit():
        arrival_answer(gate)
        rule_in_force(tool, Rule.Effect.ACCEPT)
        arrival_answer(gate, origin_reference="origin-2")

    assert received == []


def test_a_refusal_at_entry_in_a_transaction_that_rolls_back_sends_nothing(
    gate, requester, received, commit
):
    requester.is_active = False
    requester.save()

    with commit(), pytest.raises(RuntimeError, match="stop"), transaction.atomic():
        post_arrival(gate)
        raise RuntimeError("stop")

    assert received == []


@pytest.mark.parametrize(
    "past_deadline", [False, True], ids=["on-time", "past-deadline"]
)
def test_a_refusal_by_a_person_sends_the_fixed_code_and_not_the_text(
    gate, requester, decider, received, commit, past_deadline
):
    call = waiting_call()
    if past_deadline:
        change_field(call, deadline=timezone.now() - timedelta(seconds=1))
    call.refresh_from_db()

    with commit():
        decide(
            call,
            decider,
            Decision.Outcome.REFUSED,
            "secret-reason-7f3a",
            fingerprint=call.fingerprint,
        )

    assert received == [
        {
            "signal": call_refused,
            "call_id": str(call.pk),
            "server": "docs",
            "tool": "search",
            "code": REFUSED_BY_PERSON,
        }
    ]
    assert REFUSED_BY_PERSON == "refused_by_person"


def test_an_acceptance_and_a_refused_attempt_to_decide_send_no_refusal(
    gate, requester, decider, received, commit
):
    call = waiting_call()
    with commit():
        decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)
        with pytest.raises(DecisionRefused):
            decide(
                call, decider, Decision.Outcome.REFUSED, fingerprint=call.fingerprint
            )

    assert received == []


def test_the_forward_that_finds_a_lost_right_sends_requester_right_lost(
    gate, requester, decider, received, commit
):
    call = waiting_call()
    decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)
    CallRight.objects.all().delete()

    with commit():
        response = post_forward(call.pk, gate)

    assert response.json()["answer"] == "no"
    assert codes(received) == [(str(call.pk), "requester_right_lost")]


def test_a_forward_that_passes_sends_no_refusal(
    gate, requester, decider, received, commit
):
    call = waiting_call()
    decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)

    with commit():
        assert post_forward(call.pk, gate).json()["answer"] == "yes"

    assert received == []


def stop_by_disabling(agent, requester):
    agent.is_active = False
    agent.save()


def stop_by_new_key(agent, requester):
    agent.make_key()


def stop_by_leaving_the_list(agent, requester):
    agent.requesters.remove(requester)


@pytest.mark.parametrize(
    ("stop", "code"),
    [
        (stop_by_disabling, AGENT_DISABLED),
        (stop_by_new_key, AGENT_KEY_CHANGED),
        (stop_by_leaving_the_list, REQUESTER_LEFT_LIST),
    ],
    ids=["disabled", "new-key", "requester-left-the-list"],
)
def test_the_stop_of_an_agent_sends_one_signal_for_each_open_call(
    gate, requester, decider, received, commit, stop, code
):
    first = waiting_call()
    second = waiting_call(origin_reference="origin-2")
    accepted = waiting_call(origin_reference="origin-3")
    decide(
        accepted, decider, Decision.Outcome.ACCEPTED, fingerprint=accepted.fingerprint
    )
    received.clear()

    with commit():
        stop(Agent.objects.get(), requester)

    assert sorted(codes(received)) == sorted(
        (str(call.pk), code) for call in (first, second, accepted)
    )
    assert Call.objects.filter(status=CallStatus.REFUSED).count() == 3


def test_a_save_of_an_agent_that_rolls_back_sends_nothing(
    gate, requester, received, commit
):
    call = waiting_call()
    agent = Agent.objects.get()
    agent.is_active = False

    with commit(), pytest.raises(RuntimeError, match="stop"), transaction.atomic():
        agent.save()
        raise RuntimeError("stop")

    assert received == []
    assert Call.objects.get(pk=call.pk).status == CallStatus.PENDING


def test_a_receiver_that_raises_leaves_the_call_refused_and_the_gate_answered(
    gate, requester, received, commit
):
    requester.is_active = False
    requester.save()

    def failing(sender, **values):
        raise RuntimeError("receiver failed")

    call_refused.connect(failing, weak=False)
    try:
        with commit():
            response = post_arrival(gate)
    finally:
        call_refused.disconnect(failing)

    assert response.status_code == 201
    assert response.json()["answer"] == "no"
    assert Call.objects.get(pk=response.json()["call"]).status == CallStatus.REFUSED
    assert len(received) == 1
