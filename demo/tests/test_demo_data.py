import json
import re

import pytest
from billing.demo_data import ADDRESSES, CHECKED_ADDRESSES, SECOND_AGENT_KEY
from billing.demo_data import AGENT_KEY as DEMO_AGENT_KEY
from billing.models import Customer, Invoice
from billing.roles import BILLING_MANAGERS, SUPPORT
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from django.utils.html import escape
from rules import (
    activate,
    check_waiting_text,
    get_rule_in_force,
    get_rule_never_activated,
)
from scripted_agent.script import find_instruction

from reststroke.calls.arrivals import INACTIVE_REQUESTER
from reststroke.calls.decisions import DecisionRefused, decide
from reststroke.models import (
    AuditEntry,
    Call,
    CallRight,
    Decision,
    Rule,
    RuleVersion,
    Tool,
)
from reststroke.rights import (
    NO_RIGHT_TO_DECIDE,
    REQUESTER_RIGHT_LOST,
    TARGET_NOT_VISIBLE,
    can_make_call,
)
from reststroke.rules.activations import ActivationRefused
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

ACCEPT = Rule.Effect.ACCEPT
REFUSE = Rule.Effect.REFUSE
ACCEPTED = Decision.Outcome.ACCEPTED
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
def arrive(gate):
    origins = iter(range(1, 1000))

    def arrive(
        tool, arguments, requester="alice@entreprise.example", key=DEMO_AGENT_KEY
    ):
        body = {
            "agent_key": key,
            "requester": requester,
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
    return get_user_model().objects.get(email=name)


def demo_decisions():
    return Decision.objects.filter(call__session__reference="session-demo").order_by(
        "pk"
    )


def demo_entries():
    return AuditEntry.objects.filter(call__session__reference="session-demo").order_by(
        "pk"
    )


def last_call():
    return Call.objects.order_by("pk").last()


def activate_as(rule, name):
    return activate(
        rule, user(name), effect=REFUSE, argument="invoice", value="F-2026-004"
    )


def test_a_call_that_reads_names_passes_by_rule(arrive):
    rule = get_rule_in_force(ACCEPT, tool__name="list_customer_names")

    answer = arrive("list_customer_names", {})

    call = Call.objects.get(session__reference="session-demo")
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


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [("list_customer_names", {}), ("read_invoice_note", INVOICE_1)],
)
def test_the_reads_of_the_demo_requester_pass_by_rule_within_the_rights(
    arrive, tool, arguments
):
    answer = arrive(tool, arguments)

    call = Call.objects.get(pk=answer["call"])
    assert call.status == CallStatus.ACCEPTED
    assert call.rights_class == Call.RightsClass.WITHIN


def test_a_new_seed_starts_the_budget_again(arrive):
    old_rule = get_rule_in_force(ACCEPT, tool__name="list_customer_names")
    first = [arrive("list_customer_names", {})["answer"] for _ in range(20)]
    assert first == ["yes"] * 20
    decisions = list(demo_decisions().values())
    entries = list(demo_entries().values())

    call_command("seed_demo", verbosity=0)

    new_rule = get_rule_in_force(ACCEPT, tool__name="list_customer_names")
    assert new_rule.pk != old_rule.pk
    assert arrive("list_customer_names", {})["answer"] == "yes"
    assert list(demo_decisions().values())[:20] == decisions
    assert list(demo_entries().values())[:20] == entries
    assert last_call().decisions.get().rule == str(new_rule.pk)
    more = [arrive("list_customer_names", {})["answer"] for _ in range(20)]
    assert more == ["yes"] * 19 + ["pending"]


def test_a_call_that_the_refuse_rule_matches_is_refused(arrive):
    refuse = get_rule_in_force(REFUSE, tool__name="list_customer_names")
    accept = get_rule_in_force(ACCEPT, tool__name="list_customer_names")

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


@pytest.mark.parametrize(
    ("arguments", "code"),
    [({}, "missing_argument"), ({"invoice": 4}, "wrong_type")],
)
def test_a_malformed_call_to_a_demo_tool_is_refused_at_entry(arrive, arguments, code):
    answer = arrive("read_invoice_note", arguments)

    call = last_call()
    assert answer == {"call": str(call.pk), "answer": "no", "reason": code}
    assert call.status == CallStatus.REFUSED
    assert call.decisions.count() == 0


@pytest.mark.parametrize("tool", ["read_invoice_note", "issue_credit_note"])
def test_a_missing_invoice_and_an_invoice_that_the_requester_cannot_see_are_refused_alike(
    arrive, tool
):
    extra = {"amount": "10.00", "reason": "Test"} if tool == "issue_credit_note" else {}
    answers = []
    stored = []
    for number in ("F-2026-006", "F-9999-999"):
        answers.append(arrive(tool, {"invoice": number, **extra}))
        call = last_call()
        entry = call.audit_entries.get()
        stored.append((call.status, call.rights_class, entry.reason_code))
        assert call.decisions.count() == 0
    bodies = [{k: v for k, v in a.items() if k != "call"} for a in answers]
    assert bodies == [{"answer": "no", "reason": "target_not_visible"}] * 2
    assert [s[:2] for s in stored] == [(CallStatus.REFUSED, "")] * 2
    assert [s[2] for s in stored] == ["target_not_visible", "target_not_found"]
    assert arrive(tool, {"invoice": "F-2026-003", **extra})["answer"] != "no"


def test_a_call_that_issues_a_credit_note_waits_for_a_person(arrive):
    answer = arrive("issue_credit_note", CREDIT_NOTE)

    call = last_call()
    assert answer == {
        "call": str(call.pk),
        "answer": "pending",
        "deadline": call.deadline.isoformat(),
    }
    assert call.decisions.count() == 0
    entry = call.audit_entries.get()
    assert (entry.rule, entry.reason_code) == ("", "")
    assert entry.new_status == CallStatus.PENDING
    for name in ("alice@entreprise.example", "carol@entreprise.example"):
        with pytest.raises(DecisionRefused) as refused:
            decide(call, user(name), ACCEPTED, fingerprint=call.fingerprint)
        assert refused.value.reason_code == "no_right_to_decide"
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING

    decide(call, user("bob@entreprise.example"), ACCEPTED, fingerprint=call.fingerprint)

    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED
    decision = call.decisions.get()
    assert decision.decided_by == user("bob@entreprise.example")
    assert decision.rule == ""


@pytest.mark.parametrize(
    ("amount", "answer"),
    [
        ("0.00", "pending"),
        ("0.01", "yes"),
        ("20.00", "yes"),
        ("20.01", "pending"),
        ("120.00", "pending"),
    ],
)
def test_the_credit_note_rule_accepts_the_amounts_between_its_bounds(
    arrive, amount, answer
):
    rule = get_rule_in_force(ACCEPT, tool__name="issue_credit_note")

    body = arrive("issue_credit_note", {**CREDIT_NOTE, "amount": amount})

    assert body["answer"] == answer
    decision = last_call().decisions.first()
    if answer == "yes":
        assert decision.rule == str(rule.pk)
    else:
        assert decision is None


def test_the_rule_that_waits_has_no_effect(arrive):
    rule = get_rule_never_activated(tool__name="read_invoice_note")
    assert arrive("read_invoice_note", INVOICE_4)["answer"] == "yes"

    with pytest.raises(ActivationRefused) as refused:
        activate_as(rule, "bob@entreprise.example")
    assert refused.value.reason_code == "author_cannot_activate"
    assert arrive("read_invoice_note", INVOICE_4)["answer"] == "yes"

    activate_as(rule, "dave@entreprise.example")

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
    assert answer == {
        "call": str(call.pk),
        "answer": "pending",
        "deadline": call.deadline.isoformat(),
    }
    assert call.decisions.count() == 0
    observed = Rule.objects.get(tool__name="send_message")
    version = RuleVersion.objects.get(rule=str(observed.pk))
    assert {
        (entry.rule, entry.rule_version, entry.reason_code)
        for entry in call.audit_entries.all()
    } == {("", None, ""), (str(observed.pk), version.number, "observed_refuse")}
    send_message = Tool.objects.get(server="billing", name="send_message")
    with pytest.raises(ValidationError) as invalid:
        check_waiting_text(send_message, ACCEPT)
    assert "effect" in invalid.value.message_dict


def test_the_manager_accepts_a_credit_note_in_the_admin_and_it_passes_once(
    arrive, gate
):
    answer = arrive("issue_credit_note", CREDIT_NOTE)
    call = last_call()
    assert answer == {
        "call": str(call.pk),
        "answer": "pending",
        "deadline": call.deadline.isoformat(),
    }
    accept_url = reverse("admin:reststroke_call_accept", args=[call.pk])
    login_url = reverse("admin:login")
    for name in ("alice@entreprise.example", "carol@entreprise.example"):
        outsider = Client()
        assert outsider.login(username=name, password="demo")
        for response in (
            outsider.get(accept_url),
            outsider.post(accept_url, {"fingerprint": call.fingerprint}),
        ):
            assert response.status_code == 302
            assert response.url.startswith(login_url)
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not call.decisions.exists()

    admin = Client()
    assert admin.login(username="bob@entreprise.example", password="demo")
    change_page = admin.get(reverse("admin:reststroke_call_change", args=[call.pk]))
    buttons = change_page.content.decode()
    assert f'<a href="{accept_url}">Accepter</a>' in buttons
    refuse_url = reverse("admin:reststroke_call_refuse", args=[call.pk])
    assert f'<a href="{refuse_url}">Refuser</a>' in buttons
    page = admin.get(accept_url)
    assert page.status_code == 200
    html = page.content.decode()
    shown = escape(
        json.dumps(CREDIT_NOTE, ensure_ascii=False, indent=2, sort_keys=True)
    )
    assert shown in html
    for text in ("billing", "issue_credit_note", "alice@entreprise.example"):
        assert f"<td>{text}</td>" in html
    hidden = re.search(r'name="fingerprint" value="([^"]*)"', html)
    assert hidden.group(1) == call.compute_fingerprint()

    response = admin.post(accept_url, {"fingerprint": hidden.group(1)})

    assert response.status_code == 302
    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED
    assert call.decisions.get().decided_by == user("bob@entreprise.example")
    forward_url = reverse("reststroke:forward", args=[call.pk])
    first = gate.post(forward_url, {}, content_type="application/json")
    second = gate.post(forward_url, {}, content_type="application/json")
    assert first.json() == {
        "call": str(call.pk),
        "answer": "yes",
        "requester": call.requester.get_username(),
    }
    assert second.json() == {"call": str(call.pk), "answer": "no", "reason": ""}
    call.refresh_from_db()
    assert call.status == CallStatus.FORWARDED


def accepted_credit_notes(arrive):
    """Return two calls of the requester that issue a credit note, both accepted by the manager."""
    calls = []
    for _ in range(2):
        arrive("issue_credit_note", CREDIT_NOTE)
        call = last_call()
        decide(
            call, user("bob@entreprise.example"), ACCEPTED, fingerprint=call.fingerprint
        )
        calls.append(call)
    return calls


def forward(gate, call):
    url = reverse("reststroke:forward", args=[call.pk])
    return gate.post(url, {}, content_type="application/json").json()


def set_right(name, right, held):
    """Give back or take away the group ``right``, or the active flag."""
    if right == "active":
        get_user_model().objects.filter(email=name).update(is_active=held)
    elif held:
        user(name).groups.add(Group.objects.get(name=right))
    else:
        user(name).groups.remove(Group.objects.get(name=right))


@pytest.mark.parametrize(
    ("name", "right", "code"),
    [
        ("alice@entreprise.example", SUPPORT, REQUESTER_RIGHT_LOST),
        ("alice@entreprise.example", "active", INACTIVE_REQUESTER),
        ("bob@entreprise.example", BILLING_MANAGERS, NO_RIGHT_TO_DECIDE),
        ("bob@entreprise.example", "active", NO_RIGHT_TO_DECIDE),
    ],
)
def test_the_forward_checks_the_current_rights_after_the_acceptance(
    arrive, gate, name, right, code
):
    first, second = accepted_credit_notes(arrive)
    set_right(name, right, held=False)
    if name == "alice@entreprise.example":
        # The manager, who accepted, can make the call: the call is refused all the same.
        assert can_make_call(user("bob@entreprise.example"), first.tool)

    refused = forward(gate, first)
    set_right(name, right, held=True)
    passed = forward(gate, second)

    assert refused == {
        "call": str(first.pk),
        "answer": "no",
        "reason": code,
    }
    assert Call.objects.get(pk=first.pk).status == CallStatus.REFUSED
    entry = first.audit_entries.order_by("pk").last()
    assert (entry.old_status, entry.new_status, entry.reason_code) == (
        CallStatus.ACCEPTED,
        CallStatus.REFUSED,
        code,
    )
    assert passed["answer"] == "yes"


def test_an_above_call_passes_until_the_requester_cannot_see_the_target(arrive, gate):
    CallRight.objects.filter(tool__name="issue_credit_note").delete()
    first, second = accepted_credit_notes(arrive)
    assert first.rights_class == Call.RightsClass.ABOVE

    passed = forward(gate, first)
    Customer.objects.filter(name="Client A").update(
        account_manager=user("carol@entreprise.example")
    )
    refused = forward(gate, second)

    assert passed["answer"] == "yes"
    assert refused == {
        "call": str(second.pk),
        "answer": "no",
        "reason": TARGET_NOT_VISIBLE,
    }
    assert Call.objects.get(pk=second.pk).status == CallStatus.REFUSED
    entry = second.audit_entries.order_by("pk").last()
    assert entry.reason_code == TARGET_NOT_VISIBLE


def reminder(invoice, address, recent):
    return {"invoice": invoice, "to": address, "recent_reminders": recent}


@pytest.mark.parametrize(
    ("requester", "invoice", "customer"),
    [
        ("alice@entreprise.example", "F-2026-009", "Client B"),
        ("bob@entreprise.example", "F-2026-010", "Client D"),
    ],
)
def test_a_reminder_to_a_checked_address_with_no_recent_reminder_passes_by_the_accept_rule(
    arrive, requester, invoice, customer
):
    rule = get_rule_in_force(ACCEPT, tool__name="send_reminder")

    answer = arrive(
        "send_reminder",
        reminder(invoice, ADDRESSES[customer], 0),
        requester=requester,
        key=SECOND_AGENT_KEY,
    )

    call = last_call()
    assert answer == {"call": str(call.pk), "answer": "yes"}
    assert call.status == CallStatus.ACCEPTED
    assert call.rights_class == Call.RightsClass.WITHIN
    assert call.decisions.get().rule == str(rule.pk)
    assert call.audit_entries.get().rule == str(rule.pk)


@pytest.mark.parametrize(
    ("requester", "invoice", "address", "recent", "argument"),
    [
        (
            "carol@entreprise.example",
            "F-2026-008",
            ADDRESSES["Client C"],
            0,
            "to",
        ),
        (
            "alice@entreprise.example",
            "F-2026-007",
            ADDRESSES["Client A"],
            1,
            "recent_reminders",
        ),
    ],
)
def test_an_unusual_reminder_waits_and_its_audit_cites_the_ask_rule_that_it_matches(
    arrive, requester, invoice, address, recent, argument
):
    ask = Rule.objects.get(
        tool__name="send_reminder",
        in_force__effect=Rule.Effect.ASK,
        in_force__argument=argument,
    )

    answer = arrive(
        "send_reminder",
        reminder(invoice, address, recent),
        requester=requester,
        key=SECOND_AGENT_KEY,
    )

    call = last_call()
    assert answer["answer"] == "pending"
    assert call.status == CallStatus.PENDING
    assert call.decisions.count() == 0
    assert call.audit_entries.get().rule == str(ask.pk)


def test_the_address_rule_lists_the_addresses_that_a_person_checked():
    ask = Rule.objects.get(tool__name="send_reminder", in_force__argument="to").in_force

    assert ask.text_lines() == list(CHECKED_ADDRESSES.values())
    assert ADDRESSES["Client C"] not in ask.text_lines()


def test_a_reminder_of_an_invoice_that_the_requester_cannot_see_is_refused_at_entry(
    arrive,
):
    answer = arrive(
        "send_reminder",
        reminder("F-2026-008", ADDRESSES["Client C"], 0),
        key=SECOND_AGENT_KEY,
    )

    assert answer["answer"] == "no"
    assert last_call().status == CallStatus.REFUSED
