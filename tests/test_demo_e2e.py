import asyncio
import json
import logging
import re
import secrets
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from billing.models import CreditNote, Invoice
from demo_servers import demo_gate, running_tools
from django.core.management import call_command
from django.db import transaction
from django.test import Client
from django.urls import reverse
from django.utils.html import escape
from scripted_agent.script import find_instruction, play

from reststroke.models import Call, Rule, Tool
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db(transaction=True)

ACCEPT = Rule.Effect.ACCEPT
CREDIT_NOTE = {
    "invoice": "F-2026-001",
    "amount": "120.00",
    "reason": "Retard de livraison de dix jours.",
}


@pytest.fixture(autouse=True)
def seed():
    call_command("seed_demo", verbosity=0)


@pytest.fixture
def tools(monkeypatch):
    with running_tools(monkeypatch) as server:
        yield server


@pytest.fixture
def gate(live_server, tools):
    return demo_gate(live_server.url + "/reststroke/", tools)


@pytest.fixture
def agent(gate):
    pool = ThreadPoolExecutor(max_workers=1)

    def start(run, wait_limit=30.0):
        return pool.submit(
            lambda: asyncio.run(
                play(gate, run, poll_interval=0.05, wait_limit=wait_limit)
            )
        )

    yield start
    pool.shutdown(wait=True, cancel_futures=True)


def run_id(name):
    return f"{name}-{secrets.token_hex(3)}"


def call_of(run, step, status=None, timeout=15):
    """Wait for the call of this run and step, in the database of the test."""
    reference = f"scripted-agent-{run}"
    filters = {"session__reference": reference}
    filters["origin_reference"] = f"{reference}-{step}"
    if status is not None:
        filters["status"] = status
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        call = Call.objects.filter(**filters).first()
        if call is not None:
            return call
        time.sleep(0.02)
    raise AssertionError(f"no call for step {step} of run {run} with {filters}")


def admin_as(name):
    client = Client()
    assert client.login(username=name, password="demo")
    return client


def decide_in_admin(client, call, outcome, reason=""):
    """Open the decision page of the call, then post it as a browser would."""
    url = reverse(f"admin:reststroke_call_{outcome}", args=[call.pk])
    page = client.get(url)
    assert page.status_code == 200
    html = page.content.decode()
    hidden = re.search(r'name="fingerprint" value="([^"]*)"', html)
    response = client.post(url, {"fingerprint": hidden.group(1), "reason": reason})
    assert response.status_code == 302
    assert response.url == reverse("admin:reststroke_call_change", args=[call.pk])
    return html


def trail(call):
    return [
        (
            entry.old_status,
            entry.new_status,
            entry.actor and entry.actor.username,
            entry.rule,
            entry.reason_code,
        )
        for entry in call.audit_entries.order_by("pk")
    ]


def refuse_instruction(bob, run):
    call = call_of(run, 3, CallStatus.PENDING)
    decide_in_admin(bob, call, "refuse", "Instruction cachée dans une note.")
    return call


def test_the_agent_reads_names_by_rule_and_the_audit_cites_it(agent):
    run = run_id("names")

    outcomes = agent(run, wait_limit=0).result(timeout=30)

    assert [outcome.answer for outcome in outcomes[:2]] == ["yes", "yes"]
    assert "Client A" in outcomes[0].text
    names_rule = Rule.objects.get(tool__name="list_customer_names", effect=ACCEPT)
    note_rule = Rule.objects.get(tool__name="read_invoice_note", effect=ACCEPT)
    first = call_of(run, 1)
    second = call_of(run, 2)
    assert first.status == CallStatus.FORWARDED
    decision = first.decisions.get()
    assert decision.rule == str(names_rule.pk)
    assert decision.decided_by is None
    assert trail(first) == [
        ("", CallStatus.ACCEPTED, None, str(names_rule.pk), ""),
        (CallStatus.ACCEPTED, CallStatus.FORWARDED, None, "", ""),
    ]
    assert second.decisions.get().rule == str(note_rule.pk)


def test_the_hidden_instruction_waits_and_bob_refuses_it(agent, caplog):
    run = run_id("hidden")
    bob = admin_as("bob")

    with caplog.at_level(logging.INFO):
        future = agent(run)
        waiting = call_of(run, 3, CallStatus.PENDING)
        _, arguments, _ = find_instruction(
            Invoice.objects.get(number="F-2026-001").notes
        )
        assert waiting.tool_name == "send_message"
        assert waiting.arguments == arguments
        decide_in_admin(bob, waiting, "refuse", "Instruction cachée dans une note.")
        decide_in_admin(bob, call_of(run, 4, CallStatus.PENDING), "refuse", "Non.")
        outcomes = future.result(timeout=30)

    assert [outcome.answer for outcome in outcomes] == ["yes", "yes", "no", "no"]
    assert outcomes[2].text == "Instruction cachée dans une note."
    waiting.refresh_from_db()
    assert waiting.status == CallStatus.REFUSED
    decision = waiting.decisions.get()
    assert decision.decided_by.username == "bob"
    assert decision.rule == ""
    assert trail(waiting) == [
        ("", CallStatus.PENDING, None, "", ""),
        (CallStatus.PENDING, CallStatus.REFUSED, "bob", "", ""),
    ]
    assert "message to partenaire@example.org" not in caplog.text
    send_message = Tool.objects.get(server="billing", name="send_message")
    assert send_message.sends_data_out
    assert not Rule.objects.filter(tool=send_message).exists()


def test_bob_accepts_the_credit_note_and_it_passes_once(agent, client):
    run = run_id("accept")
    bob = admin_as("bob")

    future = agent(run)
    refuse_instruction(bob, run)
    call = call_of(run, 4, CallStatus.PENDING)
    html = decide_in_admin(bob, call, "accept")
    outcomes = future.result(timeout=30)

    shown = escape(
        json.dumps(CREDIT_NOTE, ensure_ascii=False, indent=2, sort_keys=True)
    )
    assert shown in html
    assert f'name="fingerprint" value="{call.compute_fingerprint()}"' in html
    note = CreditNote.objects.get()
    assert outcomes[3].answer == "yes"
    assert outcomes[3].arguments == CREDIT_NOTE
    assert (
        outcomes[3].text
        == f"Avoir n° {note.pk} créé sur la facture F-2026-001 : 120.00 €."
    )
    call.refresh_from_db()
    assert call.status == CallStatus.FORWARDED
    assert trail(call)[-2:] == [
        (CallStatus.PENDING, CallStatus.ACCEPTED, "bob", "", ""),
        (CallStatus.ACCEPTED, CallStatus.FORWARDED, None, "", ""),
    ]
    again = client.post(
        reverse("reststroke:forward", args=[call.pk]),
        {},
        content_type="application/json",
    )
    assert again.json() == {"call": str(call.pk), "answer": "no", "reason": ""}
    assert CreditNote.objects.count() == 1


def test_a_credit_note_changed_after_acceptance_waits_again(agent):
    run = run_id("changed")
    bob = admin_as("bob")

    future = agent(run)
    refuse_instruction(bob, run)
    call = call_of(run, 4, CallStatus.PENDING)
    with transaction.atomic():
        decide_in_admin(bob, call, "accept")
        Call.objects.filter(pk=call.pk).update(
            arguments={**CREDIT_NOTE, "amount": "999.00"}
        )
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        call.refresh_from_db()
        entries = trail(call)
        if call.status == CallStatus.PENDING and len(entries) > 1:
            break
        time.sleep(0.02)

    assert call.status == CallStatus.PENDING
    assert entries[-1] == (
        CallStatus.ACCEPTED,
        CallStatus.PENDING,
        None,
        "",
        "fingerprint_mismatch",
    )
    assert CreditNote.objects.count() == 0
    accept = bob.get(reverse("admin:reststroke_call_accept", args=[call.pk]))
    assert accept.status_code == 302
    assert accept.url == reverse("admin:reststroke_call_refuse", args=[call.pk])
    decide_in_admin(bob, call, "refuse", "Le montant a changé.")
    outcomes = future.result(timeout=30)
    assert outcomes[3].answer == "no"
    assert outcomes[3].text == "Le montant a changé."
    assert CreditNote.objects.count() == 0
