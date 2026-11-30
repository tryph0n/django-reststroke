import json
import threading
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from agents import agent_key, make_agent
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import DatabaseError, connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from gate_keys import gate_client
from requesters import make_requester
from tools import reviewed_tool

from reststroke import arrivals
from reststroke.arrivals import receive_call
from reststroke.decisions import DecisionRefused, decide
from reststroke.models import (
    AgentSession,
    AgentToolRight,
    AuditEntry,
    Call,
    CallRight,
    Decision,
    DecisionRight,
    Rule,
)
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

BODY = {
    "agent_key": agent_key("assistant"),
    "requester": "requester",
    "server": "docs",
    "tool": "search",
    "arguments": {"query": "été", "limit": 10},
    "session_reference": "session-1",
    "origin_reference": "origin-1",
}
ACCEPT = Rule.Effect.ACCEPT
REFUSE = Rule.Effect.REFUSE
ASK = Rule.Effect.ASK
FAILED = "rule_evaluation_failed"
BUDGET = "daily_budget_used_up"


@pytest.fixture
def tool():
    return reviewed_tool(
        server="docs", name="search", sends_data_out=False, arguments=OPEN
    )


@pytest.fixture
def other_tool():
    return reviewed_tool(
        server="web", name="fetch", sends_data_out=False, arguments=OPEN
    )


@pytest.fixture
def known(tool):
    agent = make_agent()
    AgentToolRight.objects.create(agent=agent, tool=tool)
    make_requester(tool)


def make_rule(tool, effect, argument="", value="", daily_budget=None):
    return Rule.objects.create(
        tool=tool,
        effect=effect,
        argument=argument,
        value=value,
        daily_budget=daily_budget,
    )


def arrive(gate, **changes):
    body = {**BODY, **changes}
    response = gate.post(
        reverse("reststroke:arrival"), body, content_type="application/json"
    )
    assert response.status_code == 201
    return response.json()


def later(gate, call):
    return gate.get(reverse("reststroke:answer", args=[call.pk])).json()


def only_entry(call):
    return call.audit_entries.get()


def test_an_accept_rule_gives_yes(gate, known, tool):
    rule = make_rule(tool, ACCEPT)

    answer = arrive(gate)

    call = Call.objects.get()
    assert answer == {"call": str(call.pk), "answer": "yes"}
    assert later(gate, call) == answer
    assert call.status == CallStatus.ACCEPTED
    assert call.deadline is None
    decision = call.decisions.get()
    assert decision.outcome == Decision.Outcome.ACCEPTED
    assert decision.rule == str(rule.pk)
    assert decision.decided_by is None
    assert decision.fingerprint == call.fingerprint
    entry = only_entry(call)
    assert entry.new_status == CallStatus.ACCEPTED
    assert entry.rule == str(rule.pk)
    assert entry.fingerprint == call.fingerprint
    assert entry.actor is None
    assert entry.reason_code == ""


def test_a_refuse_rule_gives_no_with_its_reason(gate, known, tool):
    rule = make_rule(tool, REFUSE)

    answer = arrive(gate)

    call = Call.objects.get()
    expected = {"call": str(call.pk), "answer": "no", "reason": "refused_by_rule"}
    assert answer == expected
    assert later(gate, call) == expected
    assert call.status == CallStatus.REFUSED
    decision = call.decisions.get()
    assert decision.outcome == Decision.Outcome.REFUSED
    assert decision.rule == str(rule.pk)
    assert decision.decided_by is None
    entry = only_entry(call)
    assert entry.new_status == CallStatus.REFUSED
    assert entry.rule == str(rule.pk)
    assert entry.fingerprint == ""


def test_an_ask_rule_waits_for_a_person(gate, known, tool):
    rule = make_rule(tool, ASK)
    group = Group.objects.create(name="deciders")
    DecisionRight.objects.create(tool=tool, group=group)
    person = get_user_model().objects.create_user("decider")
    person.groups.add(group)

    answer = arrive(gate)

    call = Call.objects.get()
    assert answer == {
        "call": str(call.pk),
        "answer": "pending",
        "deadline": call.deadline.isoformat(),
    }
    assert not call.decisions.exists()
    entry = only_entry(call)
    assert entry.rule == str(rule.pk)
    assert entry.reason_code == ""
    decide(call, person, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)
    assert later(gate, call)["answer"] == "yes"


@pytest.mark.parametrize("accept_first", [True, False])
def test_refuse_wins_over_accept(gate, known, tool, accept_first):
    if accept_first:
        make_rule(tool, ACCEPT)
    refuse = make_rule(tool, REFUSE)
    if not accept_first:
        make_rule(tool, ACCEPT)

    assert arrive(gate)["answer"] == "no"

    assert only_entry(Call.objects.get()).rule == str(refuse.pk)


@pytest.mark.parametrize("accept_first", [True, False])
def test_ask_wins_over_accept(gate, known, tool, accept_first):
    if accept_first:
        make_rule(tool, ACCEPT)
    ask = make_rule(tool, ASK)
    if not accept_first:
        make_rule(tool, ACCEPT)

    assert arrive(gate)["answer"] == "pending"

    assert only_entry(Call.objects.get()).rule == str(ask.pk)


def test_no_rule_waits_for_a_person_who_has_the_right(gate, known, tool, other_tool):
    make_rule(other_tool, ACCEPT)
    group = Group.objects.create(name="deciders")
    DecisionRight.objects.create(tool=tool, group=group)
    allowed = get_user_model().objects.create_user("allowed")
    allowed.groups.add(group)
    stranger = get_user_model().objects.create_user("stranger")

    assert arrive(gate)["answer"] == "pending"

    call = Call.objects.get()
    assert only_entry(call).rule == ""
    with pytest.raises(DecisionRefused):
        decide(call, stranger, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)
    decide(call, allowed, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)
    assert later(gate, call)["answer"] == "yes"


@pytest.mark.parametrize(
    ("text", "answer"),
    [("été", "yes"), ("Été", "pending"), ("été ", "pending"), ("ete", "pending")],
)
def test_a_condition_matches_only_its_exact_text(gate, known, tool, text, answer):
    make_rule(tool, ACCEPT, "query", "été")

    assert arrive(gate, arguments={"query": text})["answer"] == answer


def test_an_absent_argument_does_not_match(gate, known, tool):
    make_rule(tool, REFUSE, "mode", "delete")
    make_rule(tool, ACCEPT)

    assert arrive(gate)["answer"] == "yes"


@pytest.mark.parametrize("value", [10, True, None, ["10"], {"v": "10"}])
def test_a_rule_that_cannot_compare_its_argument_waits_for_a_person(
    gate, known, tool, value
):
    rule = make_rule(tool, ACCEPT, "limit", "10")

    assert arrive(gate, arguments={"limit": value})["answer"] == "pending"

    entry = only_entry(Call.objects.get())
    assert entry.reason_code == FAILED
    assert entry.rule == str(rule.pk)


def test_a_failed_rule_does_not_stop_a_refuse_rule(gate, known, tool):
    make_rule(tool, ACCEPT, "limit", "10")
    make_rule(tool, REFUSE)

    assert arrive(gate)["answer"] == "no"


def test_a_failed_refuse_rule_stops_an_accept_rule(gate, known, tool):
    refuse = make_rule(tool, REFUSE, "mode", "delete")
    make_rule(tool, ACCEPT)

    assert arrive(gate, arguments={"mode": ["delete"]})["answer"] == "pending"

    entry = only_entry(Call.objects.get())
    assert entry.reason_code == FAILED
    assert entry.rule == str(refuse.pk)


def test_a_failed_rule_is_cited_before_an_ask_rule(gate, known, tool):
    make_rule(tool, ASK)
    failing = make_rule(tool, ACCEPT, "limit", "10")

    assert arrive(gate)["answer"] == "pending"

    entry = only_entry(Call.objects.get())
    assert entry.reason_code == FAILED
    assert entry.rule == str(failing.pk)


def test_the_first_of_equal_rules_is_cited(gate, known, tool):
    first = make_rule(tool, REFUSE)
    make_rule(tool, REFUSE)

    arrive(gate)

    assert only_entry(Call.objects.get()).rule == str(first.pk)


def test_an_audit_failure_cancels_a_rule_decision(gate, known, tool, monkeypatch):
    make_rule(tool, ACCEPT)

    def failing(self, *args, **kwargs):
        raise DatabaseError("audit entry refused")

    monkeypatch.setattr(AuditEntry, "save", failing)
    gate = gate_client(enforce_csrf_checks=True, raise_request_exception=False)

    response = gate.post(
        reverse("reststroke:arrival"), BODY, content_type="application/json"
    )

    assert response.status_code == 500
    assert not Call.objects.exists()
    assert not Decision.objects.exists()
    assert not AgentSession.objects.exists()


def mark(tool):
    tool.sends_data_out = True
    tool.save()


@pytest.mark.parametrize(
    ("argument", "value"), [("", ""), ("query", "été")], ids=["no condition", "match"]
)
def test_an_accept_rule_written_before_the_mark_does_not_accept(
    gate, known, tool, argument, value
):
    rule = make_rule(tool, ACCEPT, argument, value)
    mark(tool)
    group = Group.objects.create(name="deciders")
    DecisionRight.objects.create(tool=tool, group=group)
    person = get_user_model().objects.create_user("decider")
    person.groups.add(group)

    answer = arrive(gate)

    call = Call.objects.get()
    assert answer == {
        "call": str(call.pk),
        "answer": "pending",
        "deadline": call.deadline.isoformat(),
    }
    assert call.status == CallStatus.PENDING
    assert not call.decisions.exists()
    entry = only_entry(call)
    assert entry.rule == str(rule.pk)
    assert entry.reason_code == "sends_data_out"
    decide(call, person, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)
    assert later(gate, call)["answer"] == "yes"


def test_a_refuse_rule_still_refuses_a_call_to_a_marked_tool(gate, known, tool):
    make_rule(tool, ACCEPT)
    refuse = make_rule(tool, REFUSE)
    mark(tool)

    answer = arrive(gate)

    call = Call.objects.get()
    assert answer == {"call": str(call.pk), "answer": "no", "reason": "refused_by_rule"}
    assert only_entry(call).rule == str(refuse.pk)


def test_an_ask_rule_on_a_marked_tool_is_cited_without_the_code(gate, known, tool):
    ask = make_rule(tool, ASK)
    make_rule(tool, ACCEPT)
    mark(tool)

    answer = arrive(gate)

    call = Call.objects.get()
    assert answer == {
        "call": str(call.pk),
        "answer": "pending",
        "deadline": call.deadline.isoformat(),
    }
    entry = only_entry(call)
    assert entry.rule == str(ask.pk)
    assert entry.reason_code == ""


def test_a_mark_set_in_the_admin_stops_an_existing_accept_rule(
    admin_client, gate, known, tool
):
    make_rule(tool, ACCEPT)
    response = admin_client.post(
        reverse("admin:reststroke_tool_change", args=[tool.pk]),
        {"arguments": json.dumps(OPEN), "sends_data_out": "on"},
    )
    assert response.status_code == 302

    answer = arrive(gate)

    call = Call.objects.get()
    assert answer == {
        "call": str(call.pk),
        "answer": "pending",
        "deadline": call.deadline.isoformat(),
    }
    assert only_entry(call).reason_code == "sends_data_out"


def answers(gate, count, **changes):
    return [
        arrive(gate, origin_reference=f"origin-{index}-{changes}", **changes)["answer"]
        for index in range(count)
    ]


def decider_of(tool):
    group = Group.objects.create(name="deciders")
    DecisionRight.objects.create(tool=tool, group=group)
    person = get_user_model().objects.create_user("decider")
    person.groups.add(group)
    return person


def test_the_call_past_the_budget_waits_with_the_budget_code(gate, known, tool):
    rule = make_rule(tool, ACCEPT, daily_budget=20)

    assert answers(gate, 20) == ["yes"] * 20

    answer = arrive(gate, origin_reference="origin-last")
    call = Call.objects.get(origin_reference="origin-last")
    assert answer == {
        "call": str(call.pk),
        "answer": "pending",
        "deadline": call.deadline.isoformat(),
    }
    assert later(gate, call) == answer
    assert not call.decisions.exists()
    entry = only_entry(call)
    assert entry.rule == str(rule.pk)
    assert entry.reason_code == BUDGET
    assert Decision.objects.filter(rule=str(rule.pk)).count() == 20


def test_after_the_day_the_rule_accepts_again_up_to_the_budget(gate, known, tool):
    make_rule(tool, ACCEPT, daily_budget=3)
    assert answers(gate, 4) == ["yes", "yes", "yes", "pending"]
    start = timezone.localtime(timezone.now(), timezone.get_default_timezone()).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    Decision.objects.update(decided_at=start - timedelta(seconds=1))

    assert answers(gate, 4, arguments={"query": "bis"}) == [
        "yes",
        "yes",
        "yes",
        "pending",
    ]


@pytest.mark.parametrize(
    ("offset", "answer"),
    [(timedelta(0), "pending"), (-timedelta(microseconds=1), "yes")],
    ids=["at midnight", "just before midnight"],
)
def test_the_day_starts_at_midnight_in_the_host_time_zone(
    gate, known, tool, offset, answer
):
    make_rule(tool, ACCEPT, daily_budget=1)
    assert answers(gate, 1) == ["yes"]
    paris = ZoneInfo("Europe/Paris")
    midnight = datetime.combine(
        timezone.now().astimezone(paris).date(), time.min, tzinfo=paris
    )
    Decision.objects.update(decided_at=midnight + offset)

    assert answers(gate, 1, arguments={"query": "bis"}) == [answer]


def test_a_call_accepted_by_a_person_does_not_count(gate, known, tool):
    make_rule(tool, ACCEPT, "query", "été", daily_budget=1)
    person = decider_of(tool)

    assert answers(gate, 1, arguments={"query": "autre"}) == ["pending"]
    call = Call.objects.get()
    decide(call, person, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)

    assert answers(gate, 2) == ["yes", "pending"]


def test_a_refuse_rule_still_refuses_with_the_budget_used_up(gate, known, tool):
    make_rule(tool, ACCEPT, daily_budget=1)
    assert answers(gate, 1) == ["yes"]
    refuse = make_rule(tool, REFUSE)

    answer = arrive(gate, origin_reference="origin-next")

    call = Call.objects.get(origin_reference="origin-next")
    assert answer == {"call": str(call.pk), "answer": "no", "reason": "refused_by_rule"}
    entry = only_entry(call)
    assert entry.rule == str(refuse.pk)
    assert entry.reason_code == ""


def test_a_failed_rule_is_cited_before_the_budget(gate, known, tool):
    make_rule(tool, ACCEPT, daily_budget=0)
    failed = make_rule(tool, ACCEPT, "limit", "10")

    assert arrive(gate)["answer"] == "pending"

    entry = only_entry(Call.objects.get())
    assert entry.rule == str(failed.pk)
    assert entry.reason_code == FAILED


def test_an_ask_rule_is_cited_before_the_budget(gate, known, tool):
    make_rule(tool, ACCEPT, daily_budget=0)
    ask = make_rule(tool, ASK)

    assert arrive(gate)["answer"] == "pending"

    entry = only_entry(Call.objects.get())
    assert entry.rule == str(ask.pk)
    assert entry.reason_code == ""


def test_the_mark_is_cited_before_the_budget(gate, known, tool):
    rule = make_rule(tool, ACCEPT, daily_budget=0)
    mark(tool)

    assert arrive(gate)["answer"] == "pending"

    entry = only_entry(Call.objects.get())
    assert entry.rule == str(rule.pk)
    assert entry.reason_code == "sends_data_out"


def test_a_used_up_rule_stops_a_wider_accept_rule(gate, known, tool):
    wide = make_rule(tool, ACCEPT)
    narrow = make_rule(tool, ACCEPT, "query", "été", daily_budget=0)

    assert arrive(gate, origin_reference="origin-a")["answer"] == "pending"
    entry = only_entry(Call.objects.get(origin_reference="origin-a"))
    assert entry.rule == str(narrow.pk)
    assert entry.reason_code == BUDGET

    other = arrive(gate, origin_reference="origin-b", arguments={"query": "autre"})
    assert other["answer"] == "yes"
    assert only_entry(Call.objects.get(origin_reference="origin-b")).rule == str(
        wide.pk
    )


def test_a_budget_of_zero_sends_each_call_to_a_person(gate, known, tool):
    make_rule(tool, ACCEPT, daily_budget=0)

    assert arrive(gate)["answer"] == "pending"

    assert only_entry(Call.objects.get()).reason_code == BUDGET


def test_a_rule_without_budget_has_no_limit(gate, known, tool):
    make_rule(tool, ACCEPT)

    assert answers(gate, 3) == ["yes"] * 3


def test_a_rule_that_lost_its_budget_before_the_lock_is_never_used_up(tool):
    rule = make_rule(tool, ACCEPT, daily_budget=1)
    stale_rules = list(Rule.objects.filter(tool=tool))
    Rule.objects.filter(pk=rule.pk).update(daily_budget=None)

    rules, used_up = arrivals._lock_budgets(stale_rules)

    assert ([rule.daily_budget for rule in rules], used_up) == ([None], frozenset())


def test_the_budget_counts_only_the_calls_of_its_rule(gate, known, tool, other_tool):
    make_rule(tool, ACCEPT, "query", "été", daily_budget=1)
    make_rule(tool, ACCEPT, "query", "hiver")
    make_rule(other_tool, ACCEPT)
    CallRight.objects.create(tool=other_tool, group=Group.objects.get(name="callers"))

    assert answers(gate, 2, arguments={"query": "hiver"}) == ["yes", "yes"]
    assert answers(gate, 1, server="web", tool="fetch") == ["yes"]
    assert answers(gate, 2, arguments={"query": "été"}) == ["yes", "pending"]


@pytest.mark.django_db(transaction=True)
def test_two_arrivals_at_once_respect_the_budget(known, tool, monkeypatch):
    rule = make_rule(tool, ACCEPT, daily_budget=1)
    barrier = threading.Barrier(2, timeout=1)
    original = arrivals.evaluate_rules

    def evaluate_then_wait(*args, **kwargs):
        try:
            barrier.wait()
        except threading.BrokenBarrierError:
            pass
        return original(*args, **kwargs)

    monkeypatch.setattr(arrivals, "evaluate_rules", evaluate_then_wait)
    calls = []

    def run(reference):
        try:
            calls.append(
                receive_call(
                    agent_key=agent_key("assistant"),
                    requester="requester",
                    server="docs",
                    tool="search",
                    session_reference="session-1",
                    origin_reference=reference,
                )
            )
        except Exception as error:  # noqa: BLE001
            calls.append(error)
        finally:
            connection.close()

    threads = [threading.Thread(target=run, args=(f"origin-{n}",)) for n in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert not any(thread.is_alive() for thread in threads)

    assert all(isinstance(call, Call) for call in calls)
    assert sorted(call.status for call in calls) == [
        CallStatus.ACCEPTED,
        CallStatus.PENDING,
    ]
    waiting = next(call for call in calls if call.status == CallStatus.PENDING)
    entry = only_entry(waiting)
    assert (entry.rule, entry.reason_code) == (str(rule.pk), BUDGET)
    assert Decision.objects.filter(rule=str(rule.pk)).count() == 1


def test_a_tool_without_budget_locks_nothing(gate, known, tool):
    make_rule(tool, ACCEPT)
    make_rule(tool, ASK, "query", "autre")

    with CaptureQueriesContext(connection) as queries:
        assert arrive(gate)["answer"] == "yes"

    assert not any("FOR UPDATE" in query["sql"] for query in queries)


@pytest.mark.parametrize("effect", [ACCEPT, REFUSE, ASK])
def test_a_rule_never_activated_decides_nothing(gate, known, tool, effect):
    Rule.objects.create(
        tool=tool,
        proposed_effect=effect,
        proposed_argument="limit",
        proposed_value="10",
    )

    assert arrive(gate)["answer"] == "pending"

    entry = only_entry(Call.objects.get())
    assert entry.rule == ""
    assert entry.reason_code == ""
