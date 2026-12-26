from datetime import date

import pytest
from declarations import OPEN
from inbox_calls import accepted_by
from inbox_helpers import url
from rules import NO_FACTS, rule_in_force, unsaved_rule
from tools import arrive, client_of, person, ready, reviewed_tool

from reststroke.calls.arrivals import refusal_of
from reststroke.calls.forwards import forward_call
from reststroke.models import AuditEntry, Call, Decision, Rule, Tool
from reststroke.pages.decision_view import deciders_text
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
ASK = Rule.Effect.ASK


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

    assert accept(call, first).status == CallStatus.PENDING
    assert accept(call, second).status == CallStatus.ACCEPTED
    assert list(Decision.objects.values_list("decided_by", flat=True)) == [
        first.pk,
        second.pk,
    ]


def test_the_decision_page_shows_the_raised_number_for_a_call_that_waits():
    tool = make_tool(1)
    first = person("first", tool)
    call = arrive()
    set_number(tool, 2)

    page = client_of(first).get(url("decision", call)).content.decode()

    assert "Approvals: 0 of 2" in page


def test_a_drop_of_the_number_keeps_each_person_who_accepted_a_closed_call():
    tool = make_tool(1)
    first, second = person("first", tool), person("second", tool)
    call = arrive()
    set_number(tool, 2)
    accept(call, first)
    accept(call, second)
    set_number(tool, 1)
    call.refresh_from_db()

    assert deciders_text(call, None) == "first, second"


def accepted_by_one_person(tool):
    return accept(arrive(), person("first", tool))


def accepted_by_a_rule(tool):
    rule_in_force(tool, ACCEPT)
    return arrive()


@pytest.mark.parametrize(
    ("accepted", "ask_for_two"),
    [
        pytest.param(
            accepted_by_one_person, lambda tool: set_number(tool, 2), id="person-tool"
        ),
        pytest.param(
            accepted_by_a_rule,
            lambda tool: rule_in_force(tool, ASK, approvals_needed=2),
            id="rule-rule",
        ),
    ],
)
def test_the_forward_refuses_a_call_with_fewer_persons_than_its_tool_or_a_rule_needs_now(
    accepted, ask_for_two
):
    tool = make_tool(1)
    call = accepted(tool)
    assert call.status == CallStatus.ACCEPTED
    ask_for_two(tool)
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
    ("changes", "code"),
    [
        ({}, SEVERAL_APPROVALS),
        ({"sends_data_out": True}, SENDS_DATA_OUT),
        ({"reviewed": False}, TOOL_TO_REVIEW),
    ],
    ids=["plain", "sends-data-out", "to-review"],
)
def test_an_accept_rule_leaves_a_call_to_a_tool_with_two_approvals_waiting(
    changes, code
):
    reviewed = changes.pop("reviewed", True)
    tool = make_tool(2, **changes)
    if not reviewed:
        Tool.objects.filter(pk=tool.pk).update(reviewed_fingerprint="")
    rule = rule_in_force(tool, ACCEPT)

    call = arrive()

    entry = call.audit_entries.get()
    assert (call.status, entry.rule, entry.reason_code) == (
        CallStatus.PENDING,
        str(rule.pk),
        code,
    )


host = {"sees": True, "calls": 0}


def sees_by_switch(user, target):
    host["calls"] += 1
    return host["sees"]


def test_the_check_of_several_approvals_runs_before_the_host_function_of_the_targets(
    settings,
):
    settings.RESTSTROKE_TARGET_VISIBILITY = {
        "docs/search": f"{__name__}.sees_by_switch"
    }
    host.update({"sees": True, "calls": 0})
    tool = make_tool(1, arguments={"q": {"type": "string", "target": True}})
    rule_in_force(tool, ACCEPT)
    call = arrive()
    assert call.status == CallStatus.ACCEPTED
    set_number(tool, 2)
    host.update({"sees": False, "calls": 0})

    refused, _ = forward_call(call.pk)

    assert refused.status == CallStatus.REFUSED
    assert refusal_of(Call.objects.get(pk=call.pk))[0] == SEVERAL_APPROVALS
    assert host["calls"] == 0


def test_the_code_of_several_approvals_comes_before_the_daily_budget():
    rule = unsaved_rule(ACCEPT, pk=1, daily_budget=1)

    outcome = evaluate_rules(
        [rule],
        {},
        {1},
        date(2026, 12, 21),
        NO_FACTS._replace(approvals_needed=2),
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
        NO_FACTS,
    )
    assert other.reason_code == DAILY_BUDGET_USED_UP


def test_the_code_of_the_rights_comes_after_the_daily_budget():
    rule = unsaved_rule(ACCEPT, pk=1, daily_budget=1)
    above = NO_FACTS._replace(above_rights=True)

    used_up = evaluate_rules([rule], {}, {1}, date(2026, 12, 21), above)
    free = evaluate_rules([rule], {}, set(), date(2026, 12, 21), above)

    assert (used_up.status, used_up.reason_code) == (
        CallStatus.PENDING,
        DAILY_BUDGET_USED_UP,
    )
    assert (free.status, free.reason_code) == (CallStatus.PENDING, "above_rights")
