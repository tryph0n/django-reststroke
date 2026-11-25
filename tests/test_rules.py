import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import DatabaseError
from django.test import Client
from django.urls import reverse

from reststroke.decisions import DecisionRefused, decide
from reststroke.models import (
    Agent,
    AgentSession,
    AuditEntry,
    Call,
    Decision,
    DecisionRight,
    Rule,
    Tool,
)
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

BODY = {
    "agent": "assistant",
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


@pytest.fixture
def gate():
    return Client(enforce_csrf_checks=True)


@pytest.fixture
def tool():
    return Tool.objects.create(server="docs", name="search", sends_data_out=False)


@pytest.fixture
def other_tool():
    return Tool.objects.create(server="web", name="fetch", sends_data_out=False)


@pytest.fixture
def known(tool):
    Agent.objects.create(name="assistant")
    get_user_model().objects.create_user("requester")


def make_rule(tool, effect, argument="", value=""):
    return Rule.objects.create(tool=tool, effect=effect, argument=argument, value=value)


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
    assert answer == {"call": str(call.pk), "answer": "pending"}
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
    gate = Client(enforce_csrf_checks=True, raise_request_exception=False)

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
    assert answer == {"call": str(call.pk), "answer": "pending"}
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
    assert answer == {"call": str(call.pk), "answer": "pending"}
    entry = only_entry(call)
    assert entry.rule == str(ask.pk)
    assert entry.reason_code == ""


def test_a_mark_set_in_the_admin_stops_an_existing_accept_rule(
    admin_client, gate, known, tool
):
    make_rule(tool, ACCEPT)
    response = admin_client.post(
        reverse("admin:reststroke_tool_change", args=[tool.pk]),
        {"server": "docs", "name": "search", "arguments": "{}", "sends_data_out": "on"},
    )
    assert response.status_code == 302

    answer = arrive(gate)

    call = Call.objects.get()
    assert answer == {"call": str(call.pk), "answer": "pending"}
    assert only_entry(call).reason_code == "sends_data_out"
