"""Which waiting calls carry a value that no earlier accepted call had, for a reader."""

from datetime import timedelta

import pytest
from arrival_requests import change_arguments, change_field
from django.contrib.auth.models import Group
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from inbox_calls import accepted_by
from inbox_helpers import arrive
from requesters import make_known
from rules import rule_in_force
from tools import allow_decisions, person, reviewed_tool

from reststroke.calls.decisions import AGAINST_POLICY, decide
from reststroke.calls.expiries import expire_calls
from reststroke.calls.forwards import forward_call
from reststroke.calls.outcomes import report_outcome
from reststroke.calls.precedents import AcceptedTarget, Precedents
from reststroke.content_emptying import empty_content
from reststroke.models import (
    Agent,
    AgentToolRight,
    Call,
    CallRight,
    Decision,
    DecisionRight,
    Rule,
    Tool,
)
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

DECLARED = {
    "to": {"type": "any", "required": False},
    "amount": {"type": "integer", "required": False},
    "invoice": {"type": "string", "required": False, "target": True},
    "order": {"type": "string", "required": False, "target": True},
}


def sees_each_record(user, value):
    return True


@pytest.fixture
def tool(settings):
    settings.RESTSTROKE_TARGET_VISIBILITY = {
        "docs/search": f"{__name__}.sees_each_record"
    }
    return reviewed_tool(
        server="docs",
        name="search",
        sends_data_out=True,
        arguments=DECLARED,
        main_argument="to",
    )


@pytest.fixture
def known(tool):
    return make_known(tool)


@pytest.fixture
def reader(tool, known):
    """A person whose right covers the calls to ``tool`` up to the level 1."""
    user = person("reader")
    allow_decisions(user, tool, 1)
    return user


def sent(**arguments):
    return arrive(arguments=arguments)


def accepted(user, **arguments):
    call = sent(**arguments)
    accepted_by(call, user)
    return call


def close_from_an_amount_of_7(tool):
    """Put the calls with an amount of 7 or more at the level 2, above ``reader``."""
    rule_in_force(
        tool,
        Rule.Effect.ASK,
        "amount",
        comparison=Rule.Comparison.AT_LEAST,
        lower_bound=7,
        level=2,
    )


def precedents(user, *calls):
    """Return the precedents of the calls, read again as a page reads them."""
    stored = Call.objects.filter(pk__in=[call.pk for call in calls])
    return Precedents(user, list(stored.select_related("tool")))


def cited(user, call):
    """Return the argument and the call of each "already accepted" of ``call``."""
    found = precedents(user, call).accepted_targets().get(call.pk, [])
    return [(target.argument, target.call_id) for target in found]


def test_a_value_accepted_after_the_arrival_is_no_precedent(reader):
    first, second = sent(to="ann"), sent(to="ann")

    assert precedents(reader, first, second).without_precedent() == {
        first.pk,
        second.pk,
    }

    accepted_by(first, reader)
    third = sent(to="ann")
    assert precedents(reader, first, second, third).without_precedent() == {second.pk}


def test_a_call_with_two_approvals_is_a_precedent_from_the_last_one(tool, reader):
    Tool.objects.filter(pk=tool.pk).update(approvals_needed=2)
    second_reader = person("second")
    allow_decisions(second_reader, tool, 1)
    earlier = accepted(reader, to="ann")
    between = sent(to="ann")

    assert precedents(reader, between).without_precedent() == {between.pk}

    accepted_by(earlier, second_reader)
    after = sent(to="ann")
    assert precedents(reader, between, after).without_precedent() == {between.pk}


def waiting_again_after_acceptance(reader):
    """Return a pending call that holds an acceptance: its amount changed after it."""
    call = accepted(reader, to="ann", amount=1)
    change_arguments(call, {"to": "ann", "amount": 2})
    assert forward_call(call.pk)[0].status == CallStatus.PENDING
    return Call.objects.get(pk=call.pk)


def refused(reader):
    call = waiting_again_after_acceptance(reader)
    decide(
        call,
        reader,
        Decision.Outcome.REFUSED,
        fingerprint=call.compute_fingerprint(),
        reason_code=AGAINST_POLICY,
    )


def expired(reader):
    call = waiting_again_after_acceptance(reader)
    Call.objects.filter(pk=call.pk).update(
        deadline=timezone.now() - timedelta(seconds=1)
    )
    assert expire_calls() == 1


def emptied(reader):
    call = accepted(reader, to="ann")
    forward_call(call.pk)
    assert report_outcome(call.pk, Call.Outcome.SUCCEEDED)[1]
    assert empty_content(0, now=timezone.now() + timedelta(days=2))["call"] == 1


@pytest.mark.parametrize("earlier", [refused, expired, emptied])
def test_a_refused_an_expired_and_an_emptied_call_are_no_precedent(reader, earlier):
    earlier(reader)
    call = sent(to="ann")

    found = precedents(reader, call)
    assert found.without_precedent() == {call.pk}
    assert found.with_nothing_to_compare() == {call.pk}


def test_a_forwarded_call_and_a_call_that_a_rule_accepted_are_precedents(tool, reader):
    forward_call(accepted(reader, to="ann").pk)
    Tool.objects.filter(pk=tool.pk).update(sends_data_out=False)
    rule_in_force(tool, Rule.Effect.ACCEPT, "to", "bob")
    arrive("yes", arguments={"to": "bob"})
    Rule.objects.update(in_force=None)
    Tool.objects.filter(pk=tool.pk).update(sends_data_out=True)
    calls = [sent(to="ann"), sent(to="bob"), sent(to="cid")]

    assert precedents(reader, *calls).without_precedent() == {calls[2].pk}


def level_at_the_arrival(tool, call):
    Call.objects.filter(pk=call.pk).update(level=2)


def level_rule_after_the_acceptance(tool, call):
    close_from_an_amount_of_7(tool)


@pytest.mark.parametrize(
    "closed", [level_at_the_arrival, level_rule_after_the_acceptance]
)
def test_a_call_above_the_level_of_the_reader_is_neither_a_precedent_nor_cited(
    tool, reader, closed
):
    above = person("above")
    allow_decisions(above, tool, 2)
    earlier = accepted(reader, to="ann", invoice="F-1", amount=7)
    closed(tool, earlier)
    call = sent(to="ann", invoice="F-1", amount=1)

    assert precedents(reader, call).without_precedent() == {call.pk}
    assert precedents(reader, call).with_nothing_to_compare() == {call.pk}
    assert cited(reader, call) == []
    assert precedents(above, call).without_precedent() == set()
    assert cited(above, call) == [("invoice", earlier.pk)]


def test_the_calls_that_a_level_rule_leaves_to_the_reader_still_count(tool, reader):
    """The oldest and the newest call with the value are closed, the two between are not."""
    calls = [accepted(reader, to="ann", invoice="F-1", amount=n) for n in (7, 1, 2, 7)]
    close_from_an_amount_of_7(tool)
    call = sent(to="ann", invoice="F-1", amount=1)

    assert precedents(reader, call).without_precedent() == set()
    assert cited(reader, call) == [("invoice", calls[2].pk)]


@pytest.mark.parametrize(
    ("earlier", "value"),
    [
        ("12", 12),
        ("Ann", "ann"),
        ("ann\u200b", "ann"),
        ([1, 2], [2, 1]),
    ],
    ids=["text-and-number", "capital", "hidden-character", "order-of-a-list"],
)
def test_two_values_that_differ_in_type_or_in_one_character_are_not_the_same(
    tool, reader, earlier, value
):
    accepted_with = sent(to="x")
    change_field(accepted_with, arguments={"to": earlier})
    accepted_by(accepted_with, reader)
    same, other = sent(to="x"), sent(to=value)
    change_arguments(same, {"to": earlier})

    assert precedents(reader, same, other).without_precedent() == {other.pk}


def test_each_tool_compares_its_own_main_argument_with_its_own_calls(tool, reader):
    pay = reviewed_tool(
        server="docs",
        name="pay",
        sends_data_out=True,
        arguments=DECLARED,
        main_argument="amount",
    )
    AgentToolRight.objects.create(agent=Agent.objects.get(), tool=pay)
    CallRight.objects.create(tool=pay, group=Group.objects.get(name="callers"))
    DecisionRight.objects.create(tool=pay, group=reader.groups.get(), level=1)
    close_from_an_amount_of_7(pay)
    accepted(reader, to="ann", amount=1)
    accepted_by(arrive(tool="pay", arguments={"to": "bob", "amount": 2}), reader)

    known_value = sent(to="ann", amount=7)
    value_of_the_other_tool = sent(to="bob", amount=2)
    known_amount = arrive(tool="pay", arguments={"to": "new", "amount": 2})
    amount_of_the_other_tool = arrive(tool="pay", arguments={"to": "ann", "amount": 1})
    calls = (known_value, value_of_the_other_tool)
    calls += (known_amount, amount_of_the_other_tool)

    assert precedents(reader, *calls).without_precedent() == {
        value_of_the_other_tool.pk,
        amount_of_the_other_tool.pk,
    }


def test_a_call_compares_with_nothing_until_its_tool_has_an_accepted_call(reader):
    first = sent(to="ann")
    accepted(reader, amount=1)
    second = sent(to="ann")

    found = precedents(reader, first, second)
    assert found.without_precedent() == {first.pk, second.pk}
    assert found.with_nothing_to_compare() == {first.pk}


@pytest.mark.parametrize(
    ("fields", "arguments"),
    [
        ({"sends_data_out": False}, {"to": "ann"}),
        ({"main_argument": ""}, {"to": "ann"}),
        ({"main_argument": "invoice"}, {"invoice": "F-1"}),
        ({}, {"amount": 1}),
    ],
    ids=["not-marked", "no-main-argument", "a-target", "argument-left-out"],
)
def test_a_call_with_no_value_to_compare_is_never_without_precedent(
    tool, reader, fields, arguments
):
    Tool.objects.filter(pk=tool.pk).update(**fields)
    call = sent(**arguments)

    found = precedents(reader, call)
    assert found.without_precedent() == set()
    assert found.with_nothing_to_compare() == set()


def test_each_target_cites_the_newest_accepted_call_also_after_the_arrival(
    tool, reader
):
    Tool.objects.filter(pk=tool.pk).update(sends_data_out=False)
    both = accepted(reader, invoice="F-1", order="C-1")
    call = sent(invoice="F-1", order="C-1")
    newest = accepted(reader, invoice="F-1", order="C-2")
    accepted(reader, invoice="C-1")

    targets = precedents(reader, call).accepted_targets()[call.pk]
    assert {target.argument: target for target in targets} == {
        "invoice": AcceptedTarget(
            "invoice", newest.pk, newest.decisions.get().decided_at
        ),
        "order": AcceptedTarget("order", both.pk, both.decisions.get().decided_at),
    }


def test_a_reader_who_may_not_decide_the_waiting_call_gets_no_answer(tool, reader):
    accepted(reader, invoice="F-1")
    call = sent(to="ann", invoice="F-1", amount=7)
    close_from_an_amount_of_7(tool)

    for user in (reader, person("nobody")):
        found = precedents(user, call)
        assert found.without_precedent() == set()
        assert found.with_nothing_to_compare() == set()
        assert found.accepted_targets() == {}


@pytest.mark.parametrize("level_rule", [False, True])
def test_the_number_of_queries_does_not_grow_with_the_calls(tool, reader, level_rule):
    if level_rule:
        close_from_an_amount_of_7(tool)
    root = person("root", is_superuser=True)
    for amount in (1, 7):
        accepted(root, to="ann", invoice="F-1", amount=amount)
    calls = [sent(to=f"new-{n}", invoice="F-1", amount=1) for n in range(5)]

    def queries(*waiting):
        stored = Call.objects.filter(pk__in=[call.pk for call in waiting])
        loaded = list(stored.select_related("tool"))
        with CaptureQueriesContext(connection) as captured:
            found = Precedents(reader, loaded)
            assert len(found.without_precedent()) == len(waiting)
            assert len(found.accepted_targets()) == len(waiting)
        return len(captured)

    assert queries(*calls) == queries(calls[0])


def test_a_call_with_no_answer_is_told_from_a_call_with_a_precedent(reader):
    accepted(reader, to="ann")
    with_precedent, without = sent(to="ann"), sent(to="bob")
    stranger = person("stranger")

    assert precedents(reader, with_precedent, without).has_precedent() == {
        with_precedent.pk: True,
        without.pk: False,
    }
    assert precedents(stranger, with_precedent, without).has_precedent() == {}
