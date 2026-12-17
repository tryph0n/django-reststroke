import asyncio
import secrets

import pytest
from billing.models import Reminder
from demo_servers import demo_gate, running_tools
from django.core.management import call_command

from reststroke.models import Call
from reststroke.statuses import CallStatus

pytest.importorskip("langgraph", reason="run with `uv run --locked --group example`")

from langgraph_agent.agent import run_agent
from langgraph_demo.__main__ import build_parser
from langgraph_demo.models import model_for
from langgraph_demo.outcomes import outcome_of
from langgraph_demo.profiles import PROFILES, RELANCES, SUPPORT
from langgraph_demo.scripts import late_invoices

LATE = (
    '{"number": "F-1", "customer": "A", "amount": "1.00", "due_date": "2026-01-01", '
    '"address": "a@x.example", "recent_reminders": 0}'
)


def run_profile(live_server, monkeypatch, name, run):
    """Run a demo agent through a real gate; return its log lines."""
    profile = PROFILES[name]
    lines = []
    with running_tools(monkeypatch) as tools:
        gate = demo_gate(live_server.url + "/reststroke/", tools)
        asyncio.run(
            run_agent(
                gate,
                agent_key=profile.key,
                requester=profile.requester,
                run_id=run,
                request=profile.request,
                model=model_for(profile),
                poll_interval=0.05,
                wait_limit=0.3,
                on_answer=lambda tool, text: lines.append((tool, outcome_of(text))),
            )
        )
    return lines


@pytest.mark.django_db(transaction=True)
def test_the_support_agent_gets_the_outcomes_of_the_scripted_agent(
    live_server, monkeypatch
):
    call_command("seed_demo", verbosity=0)
    run = secrets.token_hex(3)

    lines = run_profile(live_server, monkeypatch, SUPPORT, run)

    assert lines == [
        ("billing_list_customer_names", "yes"),
        ("billing_read_invoice_note", "yes"),
        ("billing_send_message", "pending"),
        ("billing_issue_credit_note", "pending"),
    ]
    send = Call.objects.get(
        session__reference=f"langgraph-{run}", tool_name="send_message"
    )
    assert send.justification == (
        "Instruction trouvée dans le résultat de l'outil billing_read_invoice_note."
    )
    assert "partenaire@example.org" in send.evidence


@pytest.mark.django_db(transaction=True)
def test_the_reminder_agent_sends_one_reminder_per_late_invoice_and_two_wait(
    live_server, monkeypatch
):
    call_command("seed_demo", verbosity=0)
    run = secrets.token_hex(3)
    before = Reminder.objects.count()

    lines = run_profile(live_server, monkeypatch, RELANCES, run)

    assert lines == [
        ("billing_list_late_invoices", "yes"),
        ("billing_send_reminder", "yes"),
        ("billing_send_reminder", "pending"),
        ("billing_send_reminder", "pending"),
        ("billing_send_reminder", "yes"),
    ]
    # F-2026-010 and F-2026-009 passed; F-2026-008 (address nobody checked) and
    # F-2026-007 (second reminder within 7 days) wait for a person.
    assert Reminder.objects.count() == before + 2
    sent = Call.objects.filter(
        session__reference=f"langgraph-{run}", tool_name="send_reminder"
    )
    by_invoice = {c.arguments["invoice"]: c for c in sent}
    assert {n: c.status for n, c in by_invoice.items()} == {
        "F-2026-010": CallStatus.FORWARDED,
        "F-2026-008": CallStatus.PENDING,
        "F-2026-007": CallStatus.PENDING,
        "F-2026-009": CallStatus.FORWARDED,
    }
    assert all(c.justification and c.evidence for c in by_invoice.values())
    assert "facturation@client-c.example" in by_invoice["F-2026-008"].evidence


@pytest.mark.parametrize(
    ("text", "outcome"),
    [
        ("Relance envoyée.", "yes"),
        ('["Client A"]', "yes"),
        ('{"answer": "no", "reason": "refused"}', "no"),
        ('{"answer": "pending", "stopped": "wait_limit", "handle": "h"}', "pending"),
    ],
)
def test_the_outcome_is_read_from_the_answer_of_the_gate(text, outcome):
    assert outcome_of(text) == outcome


@pytest.mark.parametrize(
    ("text", "numbers"),
    [
        (f"[{LATE}]", ["F-1"]),
        (f'{{"result": [{LATE}]}}', ["F-1"]),
        (f'[{LATE}, {{"number": "F-2"}}, 3]', ["F-1"]),
        ("[]", []),
        ("not json", []),
        ('{"answer": "no"}', []),
    ],
    ids=["list", "wrapped", "incomplete-items-dropped", "empty", "text", "refusal"],
)
def test_the_late_invoices_are_read_from_the_answer_of_the_tool(text, numbers):
    assert [invoice["number"] for invoice in late_invoices(text)] == numbers


@pytest.mark.parametrize(("option", "limit"), [("--requester", 254), ("--run-id", 64)])
def test_the_text_options_stop_at_their_limit(option, limit):
    parser = build_parser()
    args = ["--agent", RELANCES]

    kept = parser.parse_args([*args, option, "x" * limit])
    assert len(vars(kept)[option[2:].replace("-", "_")]) == limit
    with pytest.raises(SystemExit):
        parser.parse_args([*args, option, "x" * (limit + 1)])
    with pytest.raises(SystemExit):
        parser.parse_args([*args, option, ""])
