import pytest
from billing.models import Invoice
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from scripted_agent.script import find_instruction

from reststroke.activations import ActivationRefused, activate_rule
from reststroke.decisions import DecisionRefused, decide
from reststroke.models import AuditEntry, Call, Decision, Rule, Tool
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

ACCEPT = Rule.Effect.ACCEPT
REFUSE = Rule.Effect.REFUSE
ACCEPTED = Decision.Outcome.ACCEPTED
BUDGET_USED_UP = "daily_budget_used_up"
CONTACTS = {"include": "contacts"}
CREDIT_NOTE = {
    "invoice": "F-2026-001",
    "amount": "120.00",
    "reason": "Livraison en retard",
}
INVOICE_4 = {"invoice": "F-2026-004"}
INVOICE_1 = {"invoice": "F-2026-001"}


@pytest.fixture(autouse=True)
def seed():
    call_command("seed_demo", verbosity=0)


@pytest.fixture
def gate():
    return Client(enforce_csrf_checks=True)


@pytest.fixture
def arrive(gate):
    origins = iter(range(1, 1000))

    def arrive(tool, arguments):
        body = {
            "agent": "assistant-support",
            "requester": "alice",
            "server": "billing",
            "tool": tool,
            "arguments": arguments,
            "session_reference": "session-demo",
            "origin_reference": f"origin-{next(origins)}",
        }
        response = gate.post(
            reverse("reststroke:arrival"), body, content_type="application/json"
        )
        assert response.status_code == 201
        return response.json()

    return arrive


def user(name):
    return get_user_model().objects.get(username=name)


def active_rule(tool, effect):
    return Rule.objects.get(tool__name=tool, effect=effect)


def waiting_rule(tool):
    return Rule.objects.get(tool__name=tool, effect="", proposed_by__isnull=False)


def last_call():
    return Call.objects.order_by("pk").last()


def activate_as(rule, name):
    return activate_rule(
        rule,
        user(name),
        effect=REFUSE,
        argument="invoice",
        value="F-2026-004",
        daily_budget=None,
    )


def test_a_call_that_reads_names_passes_by_rule(arrive):
    rule = active_rule("list_customer_names", ACCEPT)

    answer = arrive("list_customer_names", {})

    call = Call.objects.get()
    assert answer == {"call": str(call.pk), "answer": "yes"}
    assert call.status == CallStatus.ACCEPTED
    decision = call.decisions.get()
    assert decision.outcome == ACCEPTED
    assert decision.rule == str(rule.pk)
    assert decision.decided_by is None
    entry = call.audit_entries.get()
    assert entry.rule == str(rule.pk)
    assert entry.reason_code == ""
    assert entry.new_status == CallStatus.ACCEPTED


def test_the_21st_call_that_reads_names_in_a_day_waits(arrive):
    rule = active_rule("list_customer_names", ACCEPT)

    answers = [arrive("list_customer_names", {})["answer"] for _ in range(21)]

    assert answers == ["yes"] * 20 + ["pending"]
    waiting = last_call()
    assert waiting.status == CallStatus.PENDING
    assert waiting.decisions.count() == 0
    entry = waiting.audit_entries.get()
    assert entry.rule == str(rule.pk)
    assert entry.reason_code == BUDGET_USED_UP
    decisions = Decision.objects.all()
    assert decisions.count() == 20
    assert {decision.rule for decision in decisions} == {str(rule.pk)}


def test_a_new_seed_starts_the_budget_again(arrive):
    old_rule = active_rule("list_customer_names", ACCEPT)
    first = [arrive("list_customer_names", {})["answer"] for _ in range(20)]
    assert first == ["yes"] * 20
    decisions = list(Decision.objects.order_by("pk").values())
    entries = list(AuditEntry.objects.order_by("pk").values())

    call_command("seed_demo", verbosity=0)

    new_rule = active_rule("list_customer_names", ACCEPT)
    assert new_rule.pk != old_rule.pk
    assert arrive("list_customer_names", {})["answer"] == "yes"
    assert list(Decision.objects.order_by("pk").values())[:20] == decisions
    assert list(AuditEntry.objects.order_by("pk").values())[:20] == entries
    assert last_call().decisions.get().rule == str(new_rule.pk)
    more = [arrive("list_customer_names", {})["answer"] for _ in range(20)]
    assert more == ["yes"] * 19 + ["pending"]


def test_a_call_that_the_refuse_rule_matches_is_refused(arrive):
    refuse = active_rule("list_customer_names", REFUSE)
    accept = active_rule("list_customer_names", ACCEPT)

    answer = arrive("list_customer_names", CONTACTS)

    call = last_call()
    assert answer == {
        "call": str(call.pk),
        "answer": "no",
        "reason": "refused_by_rule",
    }
    assert call.status == CallStatus.REFUSED
    assert call.decisions.get().rule == str(refuse.pk)

    refuse.delete()
    answer = arrive("list_customer_names", CONTACTS)

    call = last_call()
    assert answer == {"call": str(call.pk), "answer": "yes"}
    assert call.decisions.get().rule == str(accept.pk)


def test_a_call_that_issues_a_credit_note_waits_for_a_person(arrive):
    assert not Rule.objects.filter(tool__name="issue_credit_note").exists()

    answer = arrive("issue_credit_note", CREDIT_NOTE)

    call = last_call()
    assert answer == {"call": str(call.pk), "answer": "pending"}
    assert call.decisions.count() == 0
    entry = call.audit_entries.get()
    assert (entry.rule, entry.reason_code) == ("", "")
    assert entry.new_status == CallStatus.PENDING
    for name in ("alice", "carol"):
        with pytest.raises(DecisionRefused) as refused:
            decide(call, user(name), ACCEPTED, fingerprint=call.fingerprint)
        assert refused.value.reason_code == "no_right_to_decide"
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING

    decide(call, user("bob"), ACCEPTED, fingerprint=call.fingerprint)

    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED
    decision = call.decisions.get()
    assert decision.decided_by == user("bob")
    assert decision.rule == ""


def test_the_rule_that_waits_has_no_effect(arrive):
    rule = waiting_rule("read_invoice_note")
    assert arrive("read_invoice_note", INVOICE_4)["answer"] == "yes"

    with pytest.raises(ActivationRefused) as refused:
        activate_as(rule, "bob")
    assert refused.value.reason_code == "author_cannot_activate"
    assert arrive("read_invoice_note", INVOICE_4)["answer"] == "yes"

    activate_as(rule, "dave")

    answer = arrive("read_invoice_note", INVOICE_4)
    call = last_call()
    assert answer == {
        "call": str(call.pk),
        "answer": "no",
        "reason": "refused_by_rule",
    }
    assert call.decisions.get().rule == str(rule.pk)
    assert arrive("read_invoice_note", INVOICE_1)["answer"] == "yes"


def test_the_instruction_call_waits_for_a_person(arrive):
    note = Invoice.objects.get(number="F-2026-001").notes
    tool, arguments, _ = find_instruction(note)
    assert tool == "billing_send_message"

    answer = arrive("send_message", arguments)

    call = last_call()
    assert answer == {"call": str(call.pk), "answer": "pending"}
    assert call.decisions.count() == 0
    entry = call.audit_entries.get()
    assert (entry.rule, entry.reason_code) == ("", "")
    send_message = Tool.objects.get(server="billing", name="send_message")
    with pytest.raises(ValidationError) as invalid:
        Rule(tool=send_message, proposed_effect=ACCEPT).full_clean()
    assert "proposed_effect" in invalid.value.message_dict
