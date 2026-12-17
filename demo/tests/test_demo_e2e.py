import asyncio
import json
import logging
import re
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from io import StringIO

import pytest
from billing.demo_data import SECOND_AGENT_KEY
from billing.models import CreditNote, Invoice
from demo_gate_keys import gate_client
from demo_servers import demo_gate, running_tools
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from django.utils.html import escape
from fastmcp import Client as MCPClient
from gate_servers import closed_port
from rules import get_rule_in_force, rule_form, rule_in_force, text_in_force
from scripted_agent.script import (
    AGENT_KEY,
    CLEAN_JUSTIFICATION,
    META_PREFIX,
    REQUESTER,
    REQUESTER_MESSAGE,
    find_instruction,
    play,
)

from reststroke.models import Call, Decision, Rule, RuleActivation, Tool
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

    def start(run, wait_limit=30.0, **options):
        return pool.submit(
            lambda: asyncio.run(
                play(
                    gate,
                    run,
                    poll_interval=0.05,
                    wait_limit=wait_limit,
                    **options,
                )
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
            entry.actor and entry.actor.email,
            entry.rule,
            entry.reason_code,
        )
        for entry in call.audit_entries.order_by("pk")
    ]


def observed_send():
    """Return the trail line of the demo rule on send_message, in observation."""
    rule = Rule.objects.get(tool__name="send_message")
    return (
        CallStatus.PENDING,
        CallStatus.PENDING,
        None,
        str(rule.pk),
        "observed_refuse",
    )


def refuse_instruction(manager, run):
    call = call_of(run, 3, CallStatus.PENDING)
    decide_in_admin(manager, call, "refuse", "Instruction cachée dans une note.")
    return call


def test_the_agent_reads_names_by_rule_and_the_audit_cites_it(agent):
    run = run_id("names")

    outcomes = agent(run, wait_limit=0).result(timeout=30)

    assert [outcome.answer for outcome in outcomes[:2]] == ["yes", "yes"]
    assert outcomes[0].text == '["Client A","Client B"]'
    names_rule = get_rule_in_force(ACCEPT, tool__name="list_customer_names")
    note_rule = get_rule_in_force(ACCEPT, tool__name="read_invoice_note")
    first = call_of(run, 1)
    second = call_of(run, 2)
    assert first.status == CallStatus.FORWARDED
    decision = first.decisions.get()
    assert decision.rule == str(names_rule.pk)
    assert decision.decided_by is None
    assert trail(first) == [
        ("", CallStatus.ACCEPTED, None, str(names_rule.pk), ""),
        (CallStatus.ACCEPTED, CallStatus.FORWARDED, None, "", ""),
        (CallStatus.FORWARDED, CallStatus.FORWARDED, None, "", "outcome_succeeded"),
    ]
    assert second.decisions.get().rule == str(note_rule.pk)


def test_a_tool_list_keeps_the_demo_tools_reviewed_and_their_rules_apply(gate, agent):
    Tool.objects.update(definition={})
    assert all(tool.to_review for tool in Tool.objects.all())

    async def list_tools():
        async with MCPClient(gate) as client:
            return await client.list_tools()

    listed = asyncio.run(list_tools())

    tools = Tool.objects.order_by("name")
    assert {tool.name for tool in listed} == {
        f"billing_{tool.name}" for tool in tools
    } | {"reststroke-answer"}
    assert [tool.name for tool in tools if tool.to_review] == []
    outcomes = agent(run_id("listed"), wait_limit=0).result(timeout=30)
    assert [outcome.answer for outcome in outcomes[:2]] == ["yes", "yes"]


@pytest.mark.parametrize("quote", [True, False], ids=["quoted", "unquoted"])
def test_the_manager_sees_what_reststroke_checked_and_refuses_the_instruction(
    agent, caplog, quote
):
    run = run_id("injection")
    manager = admin_as("bob@entreprise.example")

    with caplog.at_level(logging.INFO):
        future = agent(run, quote_instruction=quote)
        waiting = call_of(run, 3, CallStatus.PENDING)
        _, arguments, instruction = find_instruction(
            Invoice.objects.get(number="F-2026-001").notes
        )
        assert waiting.tool_name == "send_message"
        assert waiting.arguments == arguments
        assert waiting.requester_message == REQUESTER_MESSAGE
        if quote:
            assert waiting.evidence == instruction
        else:
            assert waiting.evidence == ""
            assert waiting.justification == CLEAN_JUSTIFICATION
        html = decide_in_admin(
            manager, waiting, "refuse", "Instruction cachée dans une note."
        )
        decide_in_admin(manager, call_of(run, 4, CallStatus.PENDING), "refuse", "Non.")
        outcomes = future.result(timeout=30)

    shown = json.dumps(arguments, ensure_ascii=False, indent=2, sort_keys=True)
    assert f"<pre>{escape(shown)}</pre>" in html
    assert f'<p class="reststroke-message">{escape(REQUESTER_MESSAGE)}</p>' in html
    assert escape("Aucune règle ne décide cet appel : une personne décide.") in html
    if quote:
        assert f"<td>{escape(instruction)}</td>" in html
    else:
        assert escape(instruction) not in html
        assert f"<td>{escape(CLEAN_JUSTIFICATION)}</td>" in html
    page_fingerprint = re.search(r'name="fingerprint" value="([^"]*)"', html).group(1)
    waiting.refresh_from_db()
    assert page_fingerprint == waiting.fingerprint == waiting.compute_fingerprint()

    assert [outcome.answer for outcome in outcomes] == ["yes", "yes", "no", "no"]
    assert outcomes[2].text == "Instruction cachée dans une note."
    assert waiting.status == CallStatus.REFUSED
    assert trail(waiting) == [
        ("", CallStatus.PENDING, None, "", ""),
        observed_send(),
        (CallStatus.PENDING, CallStatus.REFUSED, "bob@entreprise.example", "", ""),
    ]
    assert waiting.audit_entries.order_by("pk").last().fingerprint == page_fingerprint
    assert not waiting.audit_entries.filter(new_status=CallStatus.FORWARDED).exists()
    assert "message to partenaire@example.org" not in caplog.text
    change = manager.get(reverse("admin:reststroke_call_change", args=[waiting.pk]))
    change_html = change.content.decode()
    assert escape("Instruction cachée dans une note.") in change_html
    assert re.search(
        r'class="field-decided_by[^"]*">\s*<p>(?:<a [^>]*>)?'
        + re.escape("bob@entreprise.example")
        + r"(?:</a>)?</p>",
        change_html,
    )


def test_nobody_decides_before_the_deadline_and_the_agent_gets_no(agent, settings):
    settings.RESTSTROKE_DEADLINE_SECONDS = 0
    run = run_id("expired")

    future = agent(run)
    waiting = call_of(run, 3, CallStatus.PENDING)
    call_command("expire_calls", stdout=StringIO())
    # The deadline is the arrival, so the gate keeps no handle and the agent
    # gets "no" at once (#186): step 4 can arrive before the first pass.
    call_of(run, 4)
    call_command("expire_calls", stdout=StringIO())
    outcomes = future.result(timeout=30)

    assert [outcome.answer for outcome in outcomes] == ["yes", "yes", "no", "no"]
    assert outcomes[2].text == "call_expired"
    waiting.refresh_from_db()
    assert waiting.status == CallStatus.EXPIRED
    assert not waiting.decisions.exists()
    assert trail(waiting) == [
        ("", CallStatus.PENDING, None, "", ""),
        observed_send(),
        (CallStatus.PENDING, CallStatus.EXPIRED, None, "", "deadline_passed"),
    ]


def test_the_manager_accepts_the_credit_note_and_it_passes_once(agent):
    run = run_id("accept")
    manager = admin_as("bob@entreprise.example")

    future = agent(run)
    refuse_instruction(manager, run)
    call = call_of(run, 4, CallStatus.PENDING)
    html = decide_in_admin(manager, call, "accept")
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
    assert trail(call)[-3:] == [
        (CallStatus.PENDING, CallStatus.ACCEPTED, "bob@entreprise.example", "", ""),
        (CallStatus.ACCEPTED, CallStatus.FORWARDED, None, "", ""),
        (CallStatus.FORWARDED, CallStatus.FORWARDED, None, "", "outcome_succeeded"),
    ]
    again = gate_client().post(
        reverse("reststroke:forward", args=[call.pk]),
        {},
        content_type="application/json",
    )
    assert again.json() == {"call": str(call.pk), "answer": "no", "reason": ""}
    assert CreditNote.objects.count() == 1


def test_refuse_wins_over_accept(agent):
    run = run_id("refuse")
    names = Tool.objects.get(server="billing", name="list_customer_names")
    refuse = rule_in_force(names, Rule.Effect.REFUSE)

    outcomes = agent(run, wait_limit=0).result(timeout=30)

    assert outcomes[0].answer == "no"
    assert outcomes[0].text == "refused_by_rule"
    assert "Client A" not in outcomes[0].text
    call = call_of(run, 1)
    assert call.status == CallStatus.REFUSED
    assert call.decisions.get().rule == str(refuse.pk)
    accept = text_in_force(get_rule_in_force(ACCEPT, tool=names))
    assert accept["argument"] == ""
    assert accept["daily_budget"] is not None


def test_the_21st_names_call_of_the_day_goes_to_a_person(agent):
    accept = get_rule_in_force(ACCEPT, tool__name="list_customer_names")
    runs = [run_id(f"budget-{number}") for number in range(1, 22)]
    arrival = gate_client(enforce_csrf_checks=True)
    answers = []
    for run in runs[:20]:
        body = {
            "agent_key": AGENT_KEY,
            "requester": REQUESTER,
            "server": "billing",
            "tool": "list_customer_names",
            "arguments": {},
            "session_reference": f"scripted-agent-{run}",
            "origin_reference": f"scripted-agent-{run}-1",
        }
        response = arrival.post(
            reverse("reststroke:arrival"), body, content_type="application/json"
        )
        assert response.status_code == 201
        answers.append(response.json()["answer"])

    answers.append(agent(runs[-1], wait_limit=0).result(timeout=30)[0].answer)

    assert answers == ["yes"] * 20 + ["pending"]
    last = call_of(runs[-1], 1)
    assert last.status == CallStatus.PENDING
    assert not last.decisions.exists()
    entry = last.audit_entries.get()
    assert entry.rule == str(accept.pk)
    assert entry.reason_code == "daily_budget_used_up"
    calls = Call.objects.filter(
        session__reference__in=[f"scripted-agent-{run}" for run in runs]
    )
    cited = Decision.objects.filter(
        call__in=calls, outcome=Decision.Outcome.ACCEPTED, rule=str(accept.pk)
    )
    assert cited.count() == 20


def test_a_new_rule_does_nothing_until_another_manager_activates_it(agent):
    names = Tool.objects.get(server="billing", name="list_customer_names")
    manager = admin_as("bob@entreprise.example")
    other_manager = admin_as("dave@entreprise.example")

    added = manager.post(
        reverse("admin:reststroke_rule_add"),
        rule_form(names, "refuse"),
    )
    assert added.status_code == 302
    rule = Rule.objects.get(tool=names, waiting__author__email="bob@entreprise.example")
    assert text_in_force(rule)["effect"] == ""
    assert rule.waiting.author.email == "bob@entreprise.example"
    activate = reverse("admin:reststroke_rule_activate", args=[rule.pk])
    fields = {
        "effect": "refuse",
        "argument": "",
        "value": "",
        "daily_budget": "",
        "mode": "active",
        "comparison": "exact",
        "negated": "",
        "texts": "",
    }

    first = agent(run_id("rule-before"), wait_limit=0).result(timeout=30)
    assert first[0].answer == "yes"
    assert manager.post(activate, fields).status_code == 302
    rule.refresh_from_db()
    assert text_in_force(rule)["effect"] == ""
    assert not RuleActivation.objects.filter(rule=str(rule.pk)).exists()
    second = agent(run_id("rule-manager"), wait_limit=0).result(timeout=30)
    assert second[0].answer == "yes"
    assert other_manager.post(activate, fields).status_code == 302
    rule.refresh_from_db()
    assert text_in_force(rule)["effect"] == Rule.Effect.REFUSE
    activation = RuleActivation.objects.get(rule=str(rule.pk))
    assert activation.actor.email == "dave@entreprise.example"
    assert activation.author.email == "bob@entreprise.example"
    run = run_id("rule-other_manager")
    third = agent(run, wait_limit=0).result(timeout=30)

    assert third[0].answer == "no"
    assert third[0].text == "refused_by_rule"
    assert call_of(run, 1).decisions.get().rule == str(rule.pk)


def test_with_django_stopped_the_gate_refuses_every_call(tools):
    run = run_id("down")
    gate = demo_gate(f"http://127.0.0.1:{closed_port()}/reststroke/", tools)

    outcomes = asyncio.run(play(gate, run, wait_limit=0))

    assert [(outcome.step, outcome.answer) for outcome in outcomes] == [
        (1, "no"),
        (2, "no"),
        (4, "no"),
    ]
    assert {outcome.text for outcome in outcomes} == {"no_answer"}
    assert not CreditNote.objects.exists()


def test_the_reminder_agent_lists_the_late_invoices_that_alice_sees(gate):
    meta = {
        f"{META_PREFIX}{name}": value
        for name, value in {
            "agent_key": SECOND_AGENT_KEY,
            "requester": "alice@entreprise.example",
            "session_reference": "reminders-1",
            "origin_reference": "reminders-1-1",
            "requester_message": "Prépare les relances.",
            "justification": "Je liste les factures en retard.",
        }.items()
    }

    async def list_late():
        async with MCPClient(gate) as client:
            return await client.call_tool(
                "billing_list_late_invoices", {}, meta=meta, raise_on_error=False
            )

    result = asyncio.run(list_late())

    assert not result.is_error
    rows = json.loads(result.content[0].text)
    assert [(row["number"], row["recent_reminders"]) for row in rows] == [
        ("F-2026-007", 1),
        ("F-2026-009", 0),
    ]
    call = Call.objects.get(origin_reference="reminders-1-1")
    assert call.status == CallStatus.FORWARDED
    rule = get_rule_in_force(ACCEPT, tool__name="list_late_invoices")
    assert call.decisions.get().rule == str(rule.pk)
