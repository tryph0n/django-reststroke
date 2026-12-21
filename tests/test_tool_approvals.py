from datetime import date

import pytest
from declarations import OPEN
from inbox_calls import accepted_by
from inbox_helpers import url
from rules import rule_in_force, unsaved_rule
from tools import arrive, client_of, person, ready, reviewed_tool

from reststroke.calls.arrivals import refusal_of
from reststroke.calls.forwards import forward_call
from reststroke.models import AuditEntry, Call, Decision, Rule, Tool
from reststroke.rules.evaluation import (
    DAILY_BUDGET_USED_UP,
    SENDS_DATA_OUT,
    SEVERAL_APPROVALS,
    TOOL_TO_REVIEW,
    evaluate_rules,
)
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

ACCEPT = Rule.Effect.ACCEPT


@pytest.fixture(autouse=True)
def english(settings):
    settings.LANGUAGE_CODE = "en"


def make_tool(approvals=1, **fields):
    fields = {"sends_data_out": False, "arguments": OPEN, **fields}
    tool = reviewed_tool(server="docs", name="search", **fields)
    Tool.objects.filter(pk=tool.pk).update(approvals_needed=approvals)
    ready(tool)
    return tool


def set_number(tool, number):
    Tool.objects.filter(pk=tool.pk).update(approvals_needed=number)


def accept(call, user):
    accepted_by(call, user)
    call.refresh_from_db()
    return call


@pytest.mark.parametrize(
    ("at_arrival", "now"),
    [(2, 2), (1, 2), (2, 1)],
    ids=["set-before-the-arrival", "raised-while-it-waits", "dropped-while-it-waits"],
)
def test_the_number_of_the_tool_and_of_the_call_decide_how_many_approvals_it_needs(
    at_arrival, now
):
    tool = make_tool(at_arrival)
    first, second = person("first", tool), person("second", tool)
    call = arrive()
    assert call.approvals_needed == at_arrival
    set_number(tool, now)

    page = client_of(first).get(url("decision", call)).content.decode()
    assert "Approvals: 0 of 2" in page
    assert accept(call, first).status == CallStatus.PENDING
    assert accept(call, second).status == CallStatus.ACCEPTED
    assert list(Decision.objects.values_list("decided_by", flat=True)) == [
        first.pk,
        second.pk,
    ]


@pytest.mark.parametrize(
    ("at_arrival", "accepters", "number"),
    [(1, 1, 2), (2, 2, 3), (1, 0, 2)],
    ids=["one-person", "two-persons", "a-rule"],
)
def test_the_forward_refuses_a_call_with_fewer_persons_than_its_tool_needs_now(
    at_arrival, accepters, number
):
    tool = make_tool(at_arrival)
    if accepters:
        call = arrive()
        for name in ("first", "second")[:accepters]:
            accept(call, person(name, tool))
    else:
        rule_in_force(tool, ACCEPT)
        call = arrive()
        assert call.status == CallStatus.ACCEPTED
    set_number(tool, number)
    decisions = Decision.objects.count()

    refused, passed = forward_call(call.pk)

    assert not passed
    assert refused.status == CallStatus.REFUSED
    last = AuditEntry.objects.filter(call=call).last()
    assert (last.reason_code, last.actor) == (SEVERAL_APPROVALS, None)
    assert last.fingerprint == call.compute_fingerprint()
    assert Decision.objects.count() == decisions
    assert refusal_of(Call.objects.get(pk=call.pk))[0] == SEVERAL_APPROVALS


@pytest.mark.parametrize(
    ("changes", "status", "code"),
    [
        ({}, CallStatus.PENDING, SEVERAL_APPROVALS),
        ({"sends_data_out": True}, CallStatus.PENDING, SENDS_DATA_OUT),
        ({"reviewed": False}, CallStatus.PENDING, TOOL_TO_REVIEW),
    ],
    ids=["plain", "sends-data-out", "to-review"],
)
def test_an_accept_rule_leaves_a_call_to_a_tool_with_two_approvals_waiting(
    changes, status, code
):
    reviewed = changes.pop("reviewed", True)
    tool = make_tool(2, **changes)
    if not reviewed:
        Tool.objects.filter(pk=tool.pk).update(reviewed_fingerprint="")
    rule = rule_in_force(tool, ACCEPT)

    call = arrive()

    entry = call.audit_entries.get()
    assert (call.status, entry.rule, entry.reason_code) == (status, str(rule.pk), code)


def test_the_code_of_several_approvals_comes_before_the_daily_budget():
    rule = unsaved_rule(ACCEPT, pk=1, daily_budget=1)

    outcome = evaluate_rules(
        [rule],
        {},
        {1},
        date(2026, 12, 21),
        sends_data_out=False,
        to_review=False,
        approvals_needed=2,
    )

    assert (outcome.status, outcome.reason_code) == (
        CallStatus.PENDING,
        SEVERAL_APPROVALS,
    )
    other = evaluate_rules(
        [rule],
        {},
        {1},
        date(2026, 12, 21),
        sends_data_out=False,
        to_review=False,
    )
    assert other.reason_code == DAILY_BUDGET_USED_UP
