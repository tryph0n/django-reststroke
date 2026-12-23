import ast
from datetime import timedelta
from pathlib import Path

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from proposal_calls import START, decide_as, decided_call, known, review_at
from rules import rule_in_force, waiting_rule
from tools import reviewed_tool, search_tool

from reststroke.models import Call, Decision, Rule, Tool
from reststroke.rules.proposals import read_proposals

pytestmark = pytest.mark.django_db

ACCEPT = Rule.Effect.ACCEPT
REFUSE = Rule.Effect.REFUSE
EVERY_CALL = ("", "")


@pytest.fixture
def tool():
    return search_tool()


def shape(tool):
    """Return each proposal as (effect, argument, value, number of calls)."""
    return [
        (p.effect, p.argument, p.value, len(p.calls))
        for p in read_proposals(tool).proposals
    ]


@pytest.mark.parametrize("effect", [ACCEPT, REFUSE])
def test_decisions_that_repeat_give_a_proposal_for_every_call_and_for_each_text(
    tool, effect
):
    first = decided_call(
        tool, {"q": "a", "page": 1, "lang": "fr", "scope": "all"}, effect, minutes=0
    )
    second = decided_call(
        tool, {"q": "a", "page": 2, "scope": "all"}, effect, minutes=10
    )
    decided_call(tool, {"q": "b", "page": 3}, effect, minutes=20)

    found = read_proposals(tool).proposals

    assert [(p.effect, p.argument, p.value) for p in found] == [
        (effect, "", ""),
        (effect, "q", "a"),
        (effect, "scope", "all"),
    ]
    assert [c.call_id for c in found[1].calls] == [second.pk, first.pk]
    assert [c.decided_at for c in found[1].calls] == [
        START + timedelta(minutes=11),
        START + timedelta(minutes=1),
    ]
    assert len(found[0].calls) == 3
    expected = ("lang", "page") if effect == ACCEPT else ()
    assert found[1].varied == expected
    assert found[0].varied == ()


def test_a_group_with_an_accepted_and_a_refused_call_gives_none_but_the_others_stay(
    tool,
):
    decided_call(tool, {"q": "a", "kind": "x"}, ACCEPT)
    decided_call(tool, {"q": "a", "kind": "y"}, ACCEPT)
    decided_call(tool, {"q": "b", "kind": "y"}, REFUSE)

    assert shape(tool) == [(ACCEPT, "q", "a", 2)]


def test_a_call_with_both_outcomes_gives_no_proposal_to_its_groups(tool):
    one = decided_call(tool, {"q": "a"}, ACCEPT)
    decide_as(one, REFUSE, known("other"), 5)
    decided_call(tool, {"q": "a"}, ACCEPT)

    assert shape(tool) == []


def spoil_the_fingerprint(call, tool):
    Call.objects.filter(pk=call.pk).update(arguments={"q": "changed"})


def refused_after_a_change(call, tool):
    spoil_the_fingerprint(call, tool)
    decide_as(call, REFUSE, known("late"), 30)


def by_a_rule(call, tool):
    Decision.objects.filter(call=call).delete()
    Decision.objects.create(call=call, outcome="accepted", rule="7", decided_at=START)


def on_the_own_call(call, tool):
    Decision.objects.filter(call=call).update(decided_by=call.requester)


def level_at_arrival(call, tool):
    Call.objects.filter(pk=call.pk).update(level=1)


def level_now(call, tool):
    rule_in_force(tool, "ask", level=1)


@pytest.mark.parametrize(
    "spoil",
    [
        spoil_the_fingerprint,
        refused_after_a_change,
        by_a_rule,
        on_the_own_call,
        level_at_arrival,
        level_now,
    ],
)
def test_a_call_that_does_not_count_leaves_no_group_of_two(tool, spoil):
    decided_call(tool, {"q": "a"}, ACCEPT, minutes=0)
    spoiled = decided_call(tool, {"q": "a"}, ACCEPT, minutes=1)
    assert shape(tool) == [(ACCEPT, "", "", 2), (ACCEPT, "q", "a", 2)]

    spoil(spoiled, tool)

    assert shape(tool) == []


def test_a_call_after_the_last_review_counts_and_one_before_does_not(tool):
    decided_call(tool, {"q": "a"}, ACCEPT, minutes=0)
    review_at(tool, 50, known("reviewer"))
    decided_call(tool, {"q": "a"}, ACCEPT, minutes=60)
    assert shape(tool) == []

    decided_call(tool, {"q": "a"}, ACCEPT, minutes=70)

    assert shape(tool) == [(ACCEPT, "", "", 2), (ACCEPT, "q", "a", 2)]


def test_a_tool_to_review_gives_no_proposal():
    tool = Tool.objects.create(server="docs", name="search", arguments={})
    decided_call(tool, {"q": "a"}, REFUSE)
    decided_call(tool, {"q": "a"}, REFUSE, level=2)

    assert read_proposals(tool).proposals == []
    assert read_proposals(tool).level == 0


def test_the_own_decision_does_not_count_but_another_on_the_same_call_does(tool):
    mine = decided_call(tool, {"q": "a"}, REFUSE)
    on_the_own_call(mine, tool)
    decide_as(mine, REFUSE, known("other"), 5)
    decided_call(tool, {"q": "a"}, REFUSE)

    assert shape(tool) == [(REFUSE, "", "", 2), (REFUSE, "q", "a", 2)]


LONG = "x" * 256


@pytest.mark.parametrize(
    "arguments",
    [
        {"q": 5},
        {"q": ""},
        {"q": LONG},
        {"q": " a"},
        {"q": "a "},
        {"q": "a\tb"},
        {"q": "a\u200bb"},
        {"q": "a\u3164b"},
        {" q": "a"},
    ],
)
def test_an_argument_that_no_rule_text_can_hold_gives_only_the_proposal_for_every_call(
    tool, arguments
):
    decided_call(tool, arguments, ACCEPT)
    decided_call(tool, arguments, ACCEPT)

    assert shape(tool) == [(ACCEPT, "", "", 2)]


def test_a_text_of_255_characters_and_with_inner_spaces_gives_a_proposal(tool):
    value = "x" * 255
    decided_call(tool, {"q": value, "r": "a b"}, ACCEPT)
    decided_call(tool, {"q": value, "r": "a b"}, ACCEPT)

    assert [(p.argument, p.value) for p in read_proposals(tool).proposals] == [
        EVERY_CALL,
        ("q", value),
        ("r", "a b"),
    ]


def test_the_arguments_of_a_call_that_is_not_an_object_give_only_the_proposal_for_every_call(
    tool,
):
    decided_call(tool, ["a"], ACCEPT)
    decided_call(tool, None, ACCEPT)

    assert shape(tool) == [(ACCEPT, "", "", 2)]


def test_no_accept_proposal_for_a_tool_marked_sends_data_out_but_refusals_stay():
    tool = reviewed_tool(
        server="docs", name="search", arguments={}, sends_data_out=True
    )
    decided_call(tool, {"q": "a"}, ACCEPT)
    decided_call(tool, {"q": "a"}, ACCEPT)
    decided_call(tool, {"q": "b"}, REFUSE)
    decided_call(tool, {"q": "b"}, REFUSE)

    assert shape(tool) == [(REFUSE, "q", "b", 2)]


def test_a_tool_that_needs_several_approvals_keeps_only_its_refuse_proposals():
    tool = reviewed_tool(server="docs", name="search", arguments={}, approvals_needed=2)
    decided_call(tool, {"q": "a"}, ACCEPT)
    decided_call(tool, {"q": "a"}, ACCEPT)
    decided_call(tool, {"q": "b"}, REFUSE)
    decided_call(tool, {"q": "b"}, REFUSE)

    assert shape(tool) == [(REFUSE, "q", "b", 2)]


def test_a_refused_call_that_needs_several_approvals_counts_for_refuse(tool):
    decided_call(tool, {"q": "a"}, REFUSE, minutes=0, approvals_needed=2)
    decided_call(tool, {"q": "a"}, REFUSE, minutes=1, approvals_needed=2)

    assert shape(tool) == [(REFUSE, "", "", 2), (REFUSE, "q", "a", 2)]


def test_an_acceptance_by_the_requester_of_a_call_that_needs_several_approvals_blocks_refuse(
    tool,
):
    first = decided_call(tool, {"q": "x"}, REFUSE, approvals_needed=2)
    decide_as(first, ACCEPT, first.requester, 5)
    decided_call(tool, {"q": "x"}, REFUSE, approvals_needed=2)

    assert shape(tool) == []


def test_an_accept_group_loses_its_calls_that_need_several_approvals_and_keeps_the_rest(
    tool,
):
    decided_call(tool, {"q": "a"}, ACCEPT, approvals_needed=2)
    decided_call(tool, {"q": "a"}, ACCEPT)
    assert shape(tool) == []

    decided_call(tool, {"q": "a"}, ACCEPT)

    assert shape(tool) == [(ACCEPT, "", "", 2), (ACCEPT, "q", "a", 2)]


def several_approvals_on_x(tool, x_calls):
    rule_in_force(tool, "ask", "q", "x", approvals_needed=2)


def a_level_on_x(tool, x_calls):
    rule_in_force(tool, "ask", "q", "x", level=1)


def a_review_after_x(tool, x_calls):
    review_at(tool, 100, known("reviewer"))


def accepted_by_their_requester(tool, x_calls):
    for call in x_calls:
        on_the_own_call(call, tool)


@pytest.mark.parametrize(
    "leave_out",
    [
        several_approvals_on_x,
        a_level_on_x,
        a_review_after_x,
        accepted_by_their_requester,
    ],
)
def test_a_left_out_call_that_a_person_accepted_blocks_the_refuse_group_it_falls_in(
    tool, leave_out
):
    x_calls = [decided_call(tool, {"q": "x"}, ACCEPT, minutes=m) for m in (0, 1)]
    for minutes in (200, 201):
        decided_call(tool, {"q": "y"}, REFUSE, minutes=minutes)

    leave_out(tool, x_calls)

    assert shape(tool) == [(REFUSE, "q", "y", 2)]


def a_stale_acceptance(tool, call):
    decide_as(call, ACCEPT, known("early"), 0, fingerprint="b" * 64)


def a_level(tool, call):
    Call.objects.filter(pk=call.pk).update(level=1)


def a_refusal_by_the_requester(tool, call):
    on_the_own_call(call, tool)


def a_review_after(tool, call):
    review_at(tool, 100, known("reviewer"))


@pytest.mark.parametrize(
    "leave_out",
    [a_stale_acceptance, a_level, a_refusal_by_the_requester, a_review_after],
)
def test_a_left_out_call_that_a_person_refused_blocks_the_accept_group_it_falls_in(
    tool, leave_out
):
    refused = decided_call(tool, {"q": "y"}, REFUSE, minutes=0)
    for minutes in (200, 201):
        decided_call(tool, {"q": "y"}, ACCEPT, minutes=minutes)

    leave_out(tool, refused)

    assert shape(tool) == []


def calls_of_two_texts(tool):
    for _ in range(2):
        decided_call(tool, {"q": "a"}, ACCEPT)
        decided_call(tool, {"q": "b"}, REFUSE)


def test_a_rule_for_every_requester_hides_the_proposal_with_its_effect_argument_and_text(
    tool,
):
    calls_of_two_texts(tool)
    assert shape(tool) == [(ACCEPT, "q", "a", 2), (REFUSE, "q", "b", 2)]

    rule_in_force(tool, ACCEPT, "q", "a", mode="observation", level=0, daily_budget=3)
    waiting_rule(tool, effect=REFUSE, argument="q", value="b", end_date=START.date())

    assert shape(tool) == []


def test_a_rule_that_differs_in_effect_argument_or_text_or_a_personal_rule_hides_none(
    tool,
):
    calls_of_two_texts(tool)
    rule_in_force(tool, REFUSE, "q", "a")
    rule_in_force(tool, ACCEPT, "r", "a")
    rule_in_force(tool, ACCEPT, "q", "c")
    personal = rule_in_force(tool, ACCEPT, "q", "a")
    personal.person = known("requester")
    personal.save()

    assert shape(tool) == [(ACCEPT, "q", "a", 2), (REFUSE, "q", "b", 2)]


def test_a_rule_for_every_call_hides_the_proposal_for_every_call(tool):
    decided_call(tool, {"q": "a"}, REFUSE)
    decided_call(tool, {"q": "b"}, REFUSE)
    assert shape(tool) == [(REFUSE, "", "", 2)]

    rule_in_force(tool, REFUSE)

    assert shape(tool) == []


def test_the_proposals_come_with_most_calls_first(tool):
    for text in ("a", "b", "b", "b", "c", "c"):
        decided_call(tool, {"q": text}, ACCEPT)

    assert shape(tool) == [
        (ACCEPT, "", "", 6),
        (ACCEPT, "q", "b", 3),
        (ACCEPT, "q", "c", 2),
    ]


def test_the_computation_writes_nothing(tool):
    decided_call(tool, {"q": "a"}, ACCEPT)
    decided_call(tool, {"q": "a"}, ACCEPT)

    with CaptureQueriesContext(connection) as queries:
        assert read_proposals(tool).proposals

    assert {q["sql"].split()[0] for q in queries} == {"SELECT"}


def test_the_queries_do_not_grow_with_the_calls(tool):
    def count():
        with CaptureQueriesContext(connection) as queries:
            read_proposals(tool)
        return len(queries)

    for _ in range(2):
        decided_call(tool, {"q": "a"}, ACCEPT)
    two = count()
    for _ in range(2):
        decided_call(tool, {"q": "a"}, ACCEPT)

    assert count() == two


def test_no_module_that_decides_a_call_imports_the_proposals():
    source = Path(__file__).parent.parent / "src" / "reststroke"
    deciding = [
        *(source / "calls").glob("*.py"),
        *(
            p
            for p in (source / "rules").glob("*.py")
            if p.name not in ("proposals.py", "from_proposal.py")
        ),
        source / "views.py",
        source / "pages" / "inbox.py",
        source / "admin" / "calls.py",
    ]
    importing = []
    for path in deciding:
        for node in ast.walk(ast.parse(path.read_text())):
            names = [a.name for a in getattr(node, "names", [])]
            module = getattr(node, "module", None) or ""
            if "proposals" in module or any("proposals" in n for n in names):
                importing.append(path.name)

    assert importing == []


def stored_level(tool):
    decided_call(tool, {"q": "a"}, "accept", minutes=10, level=1)
    return 1


def level_now_of_own_call(tool):
    rule_in_force(tool, "ask", "q", "b", level=3)
    decided_call(tool, {"q": "b"}, "refuse", minutes=10, by=known("requester"))
    return 3


@pytest.mark.parametrize(
    "left_out",
    [
        pytest.param(stored_level, id="the level stored on a left-out call"),
        pytest.param(level_now_of_own_call, id="the level a rule gives now"),
    ],
)
def test_the_read_gives_the_highest_level_now_of_every_decided_call(tool, left_out):
    decided_call(tool, {"q": "a"}, "accept", minutes=0)
    level = left_out(tool)

    assert read_proposals(tool).level == level
