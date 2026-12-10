import logging

import pytest
from arrival_requests import (
    arrival_answer,
    arrival_body,
    arrived_call,
    change_arguments,
    post_arrival,
    post_forward,
)
from django.contrib.auth.models import Group
from django.db import transaction
from gate_keys import gate_client
from requesters import make_known
from rules import rule_in_force
from tools import allow_decisions, person, search_tool

from reststroke.calls.decisions import decide
from reststroke.models import Call, Decision, OwnCallRight, Rule, Tool
from reststroke.rights import deciders_of
from reststroke.signals import call_waiting

pytestmark = pytest.mark.django_db


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    return make_known(tool)


@pytest.fixture
def received():
    """Record the values of each ``call_waiting`` that a receiver gets."""
    got = []

    def receiver(sender, **values):
        got.append({"sender": sender, **values})

    call_waiting.connect(receiver, weak=False)
    yield got
    call_waiting.disconnect(receiver)


@pytest.fixture
def commit(django_capture_on_commit_callbacks):
    """Run each callback of a commit that the block of the test makes."""
    return lambda: django_capture_on_commit_callbacks(execute=True)


def arrive(**changes):
    return Call.objects.get(pk=arrival_answer(**changes)["call"])


def test_a_call_that_waits_at_arrival_sends_the_signal_once_after_the_commit(
    gate, known, received, django_capture_on_commit_callbacks
):
    body = arrival_body(
        requester_message="text-message-7f3a",
        justification="text-justification-7f3a",
        evidence="text-evidence-7f3a",
    )
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        response = post_arrival(gate, **body)
    call = Call.objects.get(pk=response.json()["call"])

    assert received == []
    for callback in callbacks:
        callback()
    assert received == [
        {
            "sender": Call,
            "signal": call_waiting,
            "call_id": str(call.pk),
            "server": "docs",
            "tool": "search",
            "deadline": call.deadline,
        }
    ]


@pytest.mark.parametrize(
    ("effect", "changes"),
    [
        (Rule.Effect.ACCEPT, {}),
        (Rule.Effect.REFUSE, {}),
        (None, {"arguments": {"query": "x", "other": 1}}),
    ],
    ids=["accepted by a rule", "refused by a rule", "refused at entry"],
)
def test_a_call_that_does_not_wait_sends_no_signal(
    gate, known, tool, received, commit, effect, changes
):
    if effect is None:
        Tool.objects.filter(pk=tool.pk).update(arguments={"query": {"type": "string"}})
    else:
        rule_in_force(tool, effect)
    with commit():
        call = arrive(client=gate, **changes)

    assert call.status != "pending"
    assert received == []


def test_a_call_that_waits_again_after_a_change_sends_the_signal_once(
    gate, known, tool, received, commit
):
    person("decider", tool)
    rule_in_force(tool, Rule.Effect.ACCEPT)
    call = arrive(client=gate)
    change_arguments(call)
    assert received == []

    with commit():
        post_forward(call.pk, gate)

    waiting = Call.objects.get(pk=call.pk)
    assert waiting.status == "pending"
    assert [(got["call_id"], got["deadline"]) for got in received] == [
        (str(call.pk), waiting.deadline)
    ]


def test_a_forward_that_passes_or_refuses_the_call_sends_no_signal(
    gate, known, tool, received, commit
):
    decider = person("decider", tool)
    passed = arrive(client=gate)
    decide(passed, decider, Decision.Outcome.ACCEPTED, fingerprint=passed.fingerprint)
    refused = arrive(client=gate, origin_reference="origin-2")
    decide(refused, decider, Decision.Outcome.ACCEPTED, fingerprint=refused.fingerprint)
    received.clear()

    with commit():
        post_forward(passed.pk, gate)
        Tool.objects.filter(pk=tool.pk).update(arguments={})
        post_forward(refused.pk, gate)

    assert Call.objects.get(pk=passed.pk).status == "forwarded"
    assert Call.objects.get(pk=refused.pk).status == "refused"
    assert received == []


def test_an_arrival_in_a_transaction_that_rolls_back_sends_no_signal(
    gate, known, received, commit
):
    with commit(), transaction.atomic():
        arrival_answer(client=gate)
        transaction.set_rollback(True)

    assert received == []


def test_a_receiver_that_raises_changes_nothing(
    known, caplog, django_capture_on_commit_callbacks
):
    received = []

    def broken(sender, **values):
        raise RuntimeError("receiver-failure-7f3a")

    def after(sender, **values):
        received.append(values)

    call_waiting.connect(broken, weak=False)
    call_waiting.connect(after, weak=False)
    try:
        with (
            caplog.at_level(logging.ERROR, logger="django.dispatch"),
            django_capture_on_commit_callbacks(execute=True),
        ):
            response = post_arrival(gate_client())
    finally:
        call_waiting.disconnect(broken)
        call_waiting.disconnect(after)

    body = response.json()
    call = Call.objects.get(pk=body["call"])
    assert (response.status_code, body["answer"]) == (201, "pending")
    assert body["deadline"] == call.deadline.isoformat()
    assert call.status == "pending"
    assert [got["call_id"] for got in received] == [str(call.pk)]
    assert [record.name for record in caplog.records] == ["django.dispatch"]
    assert "receiver-failure-7f3a" in caplog.text


def test_the_persons_of_a_call_are_the_active_members_with_the_right(tool):
    make_known(tool, call_right=False)
    member = person("member", tool)
    person("inactive", tool, is_active=False)
    person("no-right").groups.add(Group.objects.create(name="no-right-group"))
    boss = person("boss", is_superuser=True)
    call = arrived_call()

    assert deciders_of(str(call.pk)) == [member]
    assert boss not in deciders_of(str(call.pk))


@pytest.mark.parametrize(
    ("above", "reserved", "listed"),
    [
        (False, False, True),
        (True, False, False),
        (False, True, False),
    ],
    ids=["within the rights", "above the rights", "tool that reserves it"],
)
def test_the_requester_is_a_person_of_their_call_unless_the_decision_bars_them(
    tool, above, reserved, listed
):
    requester = make_known(tool)
    allow_decisions(requester, tool)
    if reserved:
        OwnCallRight.objects.create(tool=tool, group=Group.objects.create(name="other"))
    call = arrived_call()
    if above:
        call.rights_class = Call.RightsClass.ABOVE
        call.save()

    assert (requester in deciders_of(str(call.pk))) is listed


def test_a_call_whose_tool_was_removed_has_no_persons(tool):
    make_known(tool)
    person("member", tool)
    call = arrived_call()
    Call.objects.filter(pk=call.pk).update(tool=None)

    assert deciders_of(str(call.pk)) == []
