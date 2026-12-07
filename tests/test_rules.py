import threading
from datetime import datetime, time, timedelta
from time import sleep
from zoneinfo import ZoneInfo

import pytest
from agents import agent_key, make_agent
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import DatabaseError, connection, transaction
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from gate_keys import gate_client
from requesters import make_requester
from rules import propose_and_activate, rule_in_force, waiting_rule
from tools import reviewed_tool

from reststroke.calls import arrivals
from reststroke.calls.arrivals import receive_call
from reststroke.calls.decisions import DecisionRefused, decide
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
def people():
    users = get_user_model().objects
    return users.create_superuser("author"), users.create_superuser("second")


@pytest.fixture
def known(tool):
    agent = make_agent()
    AgentToolRight.objects.create(agent=agent, tool=tool)
    make_requester(tool)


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
    rule = rule_in_force(tool, ACCEPT)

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
    rule = rule_in_force(tool, REFUSE)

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
    rule = rule_in_force(tool, ASK)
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


@pytest.mark.parametrize("accept_first", [True])
def test_refuse_wins_over_accept(gate, known, tool, accept_first):
    rule_in_force(tool, ACCEPT)
    refuse = rule_in_force(tool, REFUSE)

    assert arrive(gate)["answer"] == "no"

    assert only_entry(Call.objects.get()).rule == str(refuse.pk)


@pytest.mark.parametrize("accept_first", [True])
def test_ask_wins_over_accept(gate, known, tool, accept_first):
    rule_in_force(tool, ACCEPT)
    ask = rule_in_force(tool, ASK)

    assert arrive(gate)["answer"] == "pending"

    assert only_entry(Call.objects.get()).rule == str(ask.pk)


def test_no_rule_waits_for_a_person_who_has_the_right(gate, known, tool, other_tool):
    rule_in_force(other_tool, ACCEPT)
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
    [("été", "yes"), ("Été", "pending")],
)
def test_a_condition_matches_only_its_exact_text(gate, known, tool, text, answer):
    rule_in_force(tool, ACCEPT, "query", "été")

    assert arrive(gate, arguments={"query": text})["answer"] == answer


def test_an_absent_argument_does_not_match(gate, known, tool):
    rule_in_force(tool, REFUSE, "mode", "delete")
    rule_in_force(tool, ACCEPT)

    assert arrive(gate)["answer"] == "yes"


@pytest.mark.parametrize("value", [10])
def test_a_rule_that_cannot_compare_its_argument_waits_for_a_person(
    gate, known, tool, value
):
    rule = rule_in_force(tool, ACCEPT, "limit", "10")

    assert arrive(gate, arguments={"limit": value})["answer"] == "pending"

    entry = only_entry(Call.objects.get())
    assert entry.reason_code == FAILED
    assert entry.rule == str(rule.pk)


def test_a_failed_rule_does_not_stop_a_refuse_rule(gate, known, tool):
    rule_in_force(tool, ACCEPT, "limit", "10")
    rule_in_force(tool, REFUSE)

    assert arrive(gate)["answer"] == "no"


def test_a_failed_refuse_rule_stops_an_accept_rule(gate, known, tool):
    refuse = rule_in_force(tool, REFUSE, "mode", "delete")
    rule_in_force(tool, ACCEPT)

    assert arrive(gate, arguments={"mode": ["delete"]})["answer"] == "pending"

    entry = only_entry(Call.objects.get())
    assert entry.reason_code == FAILED
    assert entry.rule == str(refuse.pk)


def test_a_failed_rule_is_cited_before_an_ask_rule(gate, known, tool):
    rule_in_force(tool, ASK)
    failing = rule_in_force(tool, ACCEPT, "limit", "10")

    assert arrive(gate)["answer"] == "pending"

    entry = only_entry(Call.objects.get())
    assert entry.reason_code == FAILED
    assert entry.rule == str(failing.pk)


def test_the_first_of_equal_rules_is_cited(gate, known, tool):
    first = rule_in_force(tool, REFUSE)
    rule_in_force(tool, REFUSE)

    arrive(gate)

    assert only_entry(Call.objects.get()).rule == str(first.pk)


def test_an_audit_failure_cancels_a_rule_decision(gate, known, tool, monkeypatch):
    rule_in_force(tool, ACCEPT)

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


@pytest.mark.parametrize(("argument", "value"), [("", "")], ids=["no condition"])
def test_an_accept_rule_written_before_the_mark_does_not_accept(
    gate, known, tool, argument, value
):
    rule = rule_in_force(tool, ACCEPT, argument, value)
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
    rule_in_force(tool, ACCEPT)
    refuse = rule_in_force(tool, REFUSE)
    mark(tool)

    answer = arrive(gate)

    call = Call.objects.get()
    assert answer == {"call": str(call.pk), "answer": "no", "reason": "refused_by_rule"}
    assert only_entry(call).rule == str(refuse.pk)


def test_an_ask_rule_on_a_marked_tool_is_cited_without_the_code(gate, known, tool):
    ask = rule_in_force(tool, ASK)
    rule_in_force(tool, ACCEPT)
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
    rule = rule_in_force(tool, ACCEPT, daily_budget=20)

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
    rule_in_force(tool, ACCEPT, daily_budget=3)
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
    rule_in_force(tool, ACCEPT, daily_budget=1)
    assert answers(gate, 1) == ["yes"]
    paris = ZoneInfo("Europe/Paris")
    midnight = datetime.combine(
        timezone.now().astimezone(paris).date(), time.min, tzinfo=paris
    )
    Decision.objects.update(decided_at=midnight + offset)

    assert answers(gate, 1, arguments={"query": "bis"}) == [answer]


def test_a_call_accepted_by_a_person_does_not_count(gate, known, tool):
    rule_in_force(tool, ACCEPT, "query", "été", daily_budget=1)
    person = decider_of(tool)

    assert answers(gate, 1, arguments={"query": "autre"}) == ["pending"]
    call = Call.objects.get()
    decide(call, person, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)

    assert answers(gate, 2) == ["yes", "pending"]


def test_a_refuse_rule_still_refuses_with_the_budget_used_up(gate, known, tool):
    rule_in_force(tool, ACCEPT, daily_budget=1)
    assert answers(gate, 1) == ["yes"]
    refuse = rule_in_force(tool, REFUSE)

    answer = arrive(gate, origin_reference="origin-next")

    call = Call.objects.get(origin_reference="origin-next")
    assert answer == {"call": str(call.pk), "answer": "no", "reason": "refused_by_rule"}
    entry = only_entry(call)
    assert entry.rule == str(refuse.pk)
    assert entry.reason_code == ""


def test_a_failed_rule_is_cited_before_the_budget(gate, known, tool):
    rule_in_force(tool, ACCEPT, daily_budget=0)
    failed = rule_in_force(tool, ACCEPT, "limit", "10")

    assert arrive(gate)["answer"] == "pending"

    entry = only_entry(Call.objects.get())
    assert entry.rule == str(failed.pk)
    assert entry.reason_code == FAILED


def test_an_ask_rule_is_cited_before_the_budget(gate, known, tool):
    rule_in_force(tool, ACCEPT, daily_budget=0)
    ask = rule_in_force(tool, ASK)

    assert arrive(gate)["answer"] == "pending"

    entry = only_entry(Call.objects.get())
    assert entry.rule == str(ask.pk)
    assert entry.reason_code == ""


def test_the_mark_is_cited_before_the_budget(gate, known, tool):
    rule = rule_in_force(tool, ACCEPT, daily_budget=0)
    mark(tool)

    assert arrive(gate)["answer"] == "pending"

    entry = only_entry(Call.objects.get())
    assert entry.rule == str(rule.pk)
    assert entry.reason_code == "sends_data_out"


def test_a_used_up_rule_stops_a_wider_accept_rule(gate, known, tool):
    wide = rule_in_force(tool, ACCEPT)
    narrow = rule_in_force(tool, ACCEPT, "query", "été", daily_budget=0)

    assert arrive(gate, origin_reference="origin-a")["answer"] == "pending"
    entry = only_entry(Call.objects.get(origin_reference="origin-a"))
    assert entry.rule == str(narrow.pk)
    assert entry.reason_code == BUDGET

    other = arrive(gate, origin_reference="origin-b", arguments={"query": "autre"})
    assert other["answer"] == "yes"
    assert only_entry(Call.objects.get(origin_reference="origin-b")).rule == str(
        wide.pk
    )


def test_a_rule_that_lost_its_budget_before_the_lock_is_never_used_up(tool, people):
    rule = waiting_rule(tool)
    propose_and_activate(rule, people, ACCEPT, daily_budget=1)
    stale_rules = list(Rule.objects.filter(tool=tool).select_related("in_force"))
    propose_and_activate(rule, people, ACCEPT, daily_budget=None)

    rules, used_up = arrivals._lock_budgets(stale_rules)

    assert ([rule.in_force.daily_budget for rule in rules], used_up) == (
        [None],
        frozenset(),
    )


@pytest.mark.parametrize("budget", [None, 100])
def test_an_arrival_makes_as_many_queries_for_three_rules_as_for_one(
    gate, known, tool, budget
):
    rule_in_force(tool, ACCEPT, "query", "a", daily_budget=budget)
    arrive(gate, origin_reference="origin-0")

    with CaptureQueriesContext(connection) as one:
        arrive(gate, origin_reference="origin-1")
    rule_in_force(tool, ACCEPT, "query", "b", daily_budget=budget)
    rule_in_force(tool, ACCEPT, "query", "c", daily_budget=budget)
    with CaptureQueriesContext(connection) as three:
        arrive(gate, origin_reference="origin-2")

    assert len(three) == len(one)


def test_the_budget_counts_only_the_calls_of_its_rule(gate, known, tool, other_tool):
    rule_in_force(tool, ACCEPT, "query", "été", daily_budget=1)
    rule_in_force(tool, ACCEPT, "query", "hiver")
    rule_in_force(other_tool, ACCEPT)
    CallRight.objects.create(tool=other_tool, group=Group.objects.get(name="callers"))

    assert answers(gate, 2, arguments={"query": "hiver"}) == ["yes", "yes"]
    assert answers(gate, 1, server="web", tool="fetch") == ["yes"]
    assert answers(gate, 2, arguments={"query": "été"}) == ["yes", "pending"]


@pytest.mark.django_db(transaction=True)
def test_two_arrivals_at_once_respect_the_budget(known, tool, monkeypatch):
    rule = rule_in_force(tool, ACCEPT, daily_budget=1)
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


def _a_connection_waits_for_a_lock():
    with connection.cursor() as cursor:
        for _ in range(500):
            cursor.execute(
                "SELECT count(*) FROM pg_locks WHERE NOT granted AND pg_backend_pid() = ANY(pg_blocking_pids(pid))"
            )
            if cursor.fetchone()[0]:
                return True
            sleep(0.01)
    return False


@pytest.mark.django_db(transaction=True)
def test_an_arrival_that_waits_for_the_lock_is_decided_by_the_new_version(
    known, tool, people
):
    rule = waiting_rule(tool)
    propose_and_activate(rule, people, ACCEPT, daily_budget=5)
    first = receive_call(
        agent_key=agent_key("assistant"),
        requester="requester",
        server="docs",
        tool="search",
        session_reference="session-1",
        origin_reference="origin-0",
    )
    assert first.status == CallStatus.ACCEPTED
    waiting = []

    def arrival():
        try:
            waiting.append(
                receive_call(
                    agent_key=agent_key("assistant"),
                    requester="requester",
                    server="docs",
                    tool="search",
                    session_reference="session-1",
                    origin_reference="origin-1",
                )
            )
        except Exception as error:  # noqa: BLE001
            waiting.append(error)
        finally:
            connection.close()

    thread = threading.Thread(target=arrival)
    with transaction.atomic():
        Rule.objects.select_for_update().get(pk=rule.pk)
        thread.start()
        assert _a_connection_waits_for_a_lock()
        propose_and_activate(rule, people, ACCEPT, daily_budget=1)
    thread.join(timeout=10)
    assert not thread.is_alive()

    [call] = waiting
    assert isinstance(call, Call)
    entry = only_entry(call)
    assert (call.status, entry.reason_code, entry.rule_version) == (
        CallStatus.PENDING,
        BUDGET,
        2,
    )


def test_a_tool_without_budget_locks_nothing(gate, known, tool):
    rule_in_force(tool, ACCEPT)
    rule_in_force(tool, ASK, "query", "autre")

    with CaptureQueriesContext(connection) as queries:
        assert arrive(gate)["answer"] == "yes"

    assert not any("FOR UPDATE" in query["sql"] for query in queries)


@pytest.mark.parametrize("effect", [ACCEPT])
def test_a_rule_never_activated_decides_nothing(gate, known, tool, effect):
    waiting_rule(tool, effect=effect, argument="limit", value="10")

    assert arrive(gate)["answer"] == "pending"

    entry = only_entry(Call.objects.get())
    assert entry.rule == ""
    assert entry.reason_code == ""
