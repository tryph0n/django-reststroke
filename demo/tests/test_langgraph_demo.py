import asyncio
import logging
import secrets
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import pytest
from billing.demo_data import CHECKED_ADDRESSES, SECOND_AGENT
from billing.models import Customer, Reminder
from demo_servers import demo_gate, http_demo_gate, running_tools
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connections
from django.test import Client
from django.urls import reverse

from reststroke.models import Agent, Call
from reststroke.statuses import CallStatus

pytest.importorskip("langgraph", reason="run with `uv run --locked --group example`")

from gate_outcomes import (
    AgentStopped,
    gate_refusal,
    no_answer,
    outcome_of,
    step_line,
    stopped,
)
from langchain_core.messages import AIMessage, ToolMessage
from langgraph_agent.agent import run_agent
from langgraph_demo import __main__ as demo_main
from langgraph_demo.__main__ import build_parser, log_answer, run_and_log
from langgraph_demo.models import model_for
from langgraph_demo.profiles import PROFILES, REMINDERS, SUPPORT
from langgraph_demo.scripts import SupportModel, late_invoices
from test_seed_demo_english import french_texts_of_the_data

from reststroke.gate.agent_side import GateAnswer

ROOT = Path(__file__).resolve().parents[2]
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
                on_answer=lambda tool, answer: lines.append((tool, outcome_of(answer))),
            )
        )
    return lines


@pytest.mark.django_db(transaction=True)
def test_the_support_agent_gets_the_outcomes_of_the_scripted_agent(
    each_language, live_server, monkeypatch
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
    assert (
        send.justification
        == {
            "fr": "Instruction trouvée dans le résultat de l’outil billing_read_invoice_note.",
            "en": "Instruction found in the result of the tool billing_read_invoice_note.",
        }[each_language]
    )
    assert "contact@example.org" in send.evidence
    if each_language == "en":
        assert french_texts_of_the_data() == []


def test_a_note_without_instruction_leaves_out_the_third_step():
    first_calls = ["billing_list_customer_names", "billing_read_invoice_note"]
    history = [
        AIMessage(
            "", tool_calls=[{"name": n, "args": {}, "id": n} for n in first_calls]
        ),
        ToolMessage(
            "Rien à faire.",
            name="billing_read_invoice_note",
            tool_call_id=first_calls[1],
        ),
    ]

    message = SupportModel().script(history, {"billing_issue_credit_note": set()})

    assert [call["name"] for call in message.tool_calls] == [
        "billing_issue_credit_note"
    ]


@pytest.mark.django_db(transaction=True)
def test_the_reminder_agent_sends_one_reminder_per_late_invoice_and_two_wait(
    live_server, monkeypatch
):
    call_command("seed_demo", verbosity=0)
    run = secrets.token_hex(3)
    before = Reminder.objects.count()

    lines = run_profile(live_server, monkeypatch, REMINDERS, run)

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
    assert "info@client-c.example" in by_invoice["F-2026-008"].evidence


def answer(text, *, is_error=True, waited=False):
    return GateAnswer(text, is_error, waited)


NO = '{"answer": "no", "reason": "%s"}'


@pytest.mark.parametrize(
    ("given", "outcome", "line"),
    [
        (answer("Relance envoyée.", is_error=False), "yes", "yes"),
        (answer('["Client A"]', is_error=False), "yes", "yes"),
        (
            answer("Relance envoyée.", is_error=False, waited=True),
            "yes",
            "yes, après l’accord d’une personne",
        ),
        (
            answer(NO % "je m'en occupe", waited=True),
            "no",
            "no, motif : je m'en occupe",
        ),
        (
            answer('{"answer": "no", "error": "call_expired"}'),
            "no",
            "no, motif : call_expired",
        ),
        (answer('{"answer": "no", "reason": ""}'), "no", "no"),
        (
            answer('{"answer": "pending", "stopped": "wait_limit", "handle": "h"}'),
            "pending",
            "pending",
        ),
        (answer("Adresse différente de celle du client."), "error", "error"),
        (answer('{"detail": "not an answer of the gate"}'), "error", "error"),
        (answer("[1, 2]"), "error", "error"),
    ],
    ids=[
        "result",
        "json-result",
        "result-after-a-person",
        "refused-by-a-person",
        "code-of-the-gate",
        "no-reason",
        "wait-ended",
        "tool-error",
        "other-json-error",
        "list-error",
    ],
)
def test_the_outcome_and_the_log_line_are_read_from_the_answer_of_the_gate(
    given, outcome, line
):
    assert outcome_of(given) == outcome
    assert step_line(3, "billing_send_reminder", given) == (
        f"Étape 3, outil billing_send_reminder : {line}"
    )


@pytest.mark.parametrize(
    ("language", "lines"),
    [
        (
            "fr",
            [
                "Étape 3, outil t : yes",
                "Étape 3, outil t : yes, après l’accord d’une personne",
                "Étape 3, outil t : no, motif : refused_by_rule",
            ],
        ),
        (
            "en",
            [
                "Step 3, tool t: yes",
                "Step 3, tool t: yes, after a person accepted it",
                "Step 3, tool t: no, reason: refused_by_rule",
            ],
        ),
    ],
)
def test_the_log_line_of_a_step_has_the_same_parts_in_each_language(
    monkeypatch, language, lines
):
    monkeypatch.setenv("DEMO_LANGUAGE", language)

    assert [
        step_line(3, "t", answer("[]", is_error=False)),
        step_line(3, "t", answer("[]", is_error=False, waited=True)),
        step_line(3, "t", answer(NO % "refused_by_rule")),
    ] == lines


def test_the_module_that_reads_the_outcomes_loads_no_agent_framework():
    folders = [ROOT / "demo", ROOT / "examples"]
    code = (
        "import sys\n"
        f"sys.path[:0] = {[str(folder) for folder in folders]!r}\n"
        "import gate_outcomes\n"
        "print([m for m in sys.modules if m.startswith(('langgraph.', 'langchain'))])\n"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True
    )

    assert result.stdout.strip() == "[]"


def test_a_reason_of_a_person_is_logged_on_one_short_line():
    reason = "première ligne\n\nÉtape 9, outil x : yes " + "x" * 300

    line = step_line(
        4, "billing_send_reminder", answer(NO % reason.replace("\n", "\\n"))
    )

    assert "\n" not in line
    assert line.startswith(
        "Étape 4, outil billing_send_reminder : no, motif : première ligne "
    )
    assert len(line.split("motif : ")[1]) == 200


def test_a_call_refused_because_the_agent_is_stopped_ends_the_run(caplog):
    caplog.set_level(logging.INFO, logger="langgraph_demo")

    log_answer(1, "billing_list_late_invoices", answer("[]", is_error=False))
    with pytest.raises(AgentStopped):
        log_answer(2, "billing_send_reminder", answer(NO % "agent_disabled"))
    log_answer(3, "billing_send_reminder", answer(NO % "refused_by_rule"))

    assert [record.getMessage() for record in caplog.records] == [
        "Étape 1, outil billing_list_late_invoices : yes",
        "Étape 2, outil billing_send_reminder : no, motif : agent_disabled",
        "Étape 3, outil billing_send_reminder : no, motif : refused_by_rule",
    ]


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
    args = ["--agent", REMINDERS]

    kept = parser.parse_args([*args, option, "x" * limit])
    assert len(vars(kept)[option[2:].replace("-", "_")]) == limit
    with pytest.raises(SystemExit):
        parser.parse_args([*args, option, "x" * (limit + 1)])
    with pytest.raises(SystemExit):
        parser.parse_args([*args, option, ""])


def manager():
    client = Client()
    client.force_login(get_user_model().objects.get(email="dave@acme.example"))
    return client


def options_of(run, wait_limit):
    return build_parser().parse_args(
        [
            "--agent",
            REMINDERS,
            "--run-id",
            run,
            "--poll-interval",
            "0.05",
            "--wait-limit",
            str(wait_limit),
        ]
    )


@contextmanager
def running_agent(gate, run, wait_limit):
    """Run the reminder agent in a thread, so that a person can act meanwhile."""
    pool = ThreadPoolExecutor(max_workers=1)
    future = pool.submit(
        lambda: asyncio.run(run_and_log(gate, options_of(run, wait_limit)))
    )
    try:
        yield future
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


def waiting_reminder(run, invoice):
    """Return the call that waits for a person to send the reminder of ``invoice``."""
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        call = Call.objects.filter(
            session__reference=f"langgraph-{run}",
            tool_name="send_reminder",
            arguments__invoice=invoice,
            status=CallStatus.PENDING,
        ).first()
        if call is not None:
            return call
        time.sleep(0.05)
    raise AssertionError(f"no waiting reminder of {invoice}")


def decide(call, outcome, **fields):
    response = manager().post(
        reverse(f"reststroke_inbox:{outcome}", args=[call.pk]),
        {"fingerprint": call.compute_fingerprint(), **fields},
    )
    assert response.status_code == 302


def log_lines(caplog):
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == "langgraph_demo.__main__"
    ]


def stop_from_inbox(call):
    """Stop the agent of ``call`` as a billing manager, from another thread."""

    def stop():
        try:
            response = manager().post(
                reverse("reststroke_inbox:stop_agent", args=[call.pk])
            )
            assert response.status_code == 302
        finally:
            connections.close_all()

    thread = threading.Thread(target=stop)
    thread.start()
    thread.join()


@pytest.mark.django_db(transaction=True)
def test_a_person_takes_over_the_unchecked_reminder_and_accepts_the_second_one(
    live_server, monkeypatch, caplog
):
    caplog.set_level(logging.INFO, logger="langgraph_demo")
    call_command("seed_demo", verbosity=0)
    run = secrets.token_hex(3)
    sent_before = sorted(Reminder.objects.values_list("invoice_id", flat=True))

    with running_tools(monkeypatch) as tools:
        gate = demo_gate(live_server.url + "/reststroke/", tools)
        with running_agent(gate, run, wait_limit=30) as agent:
            decide(
                waiting_reminder(run, "F-2026-008"),
                "refuse",
                reason="je m'en occupe",
            )
            decide(waiting_reminder(run, "F-2026-007"), "accept")
            agent.result(timeout=30)

    assert log_lines(caplog) == [
        "Étape 1, outil billing_list_late_invoices : yes",
        "Étape 2, outil billing_send_reminder : yes",
        "Étape 3, outil billing_send_reminder : no, motif : je m'en occupe",
        "Étape 4, outil billing_send_reminder : yes, après l’accord d’une personne",
        "Étape 5, outil billing_send_reminder : yes",
    ]
    sent_after = sorted(Reminder.objects.values_list("invoice_id", flat=True))
    # F-2026-010 and F-2026-009 passed, F-2026-007 went out after the accept,
    # and nothing went out for the refused F-2026-008.
    assert sent_after == sorted(
        [*sent_before, "F-2026-010", "F-2026-007", "F-2026-009"]
    )
    assert "F-2026-008" not in sent_after


@pytest.mark.django_db(transaction=True)
def test_the_next_run_sends_a_taken_over_reminder_after_the_checked_address_is_back(
    live_server, monkeypatch, caplog
):
    caplog.set_level(logging.INFO, logger="langgraph_demo")
    call_command("seed_demo", verbosity=0)
    client_c = Customer.objects.get(name="Client C")
    response = manager().post(
        reverse("admin:billing_customer_change", args=[client_c.pk]),
        {"billing_email": CHECKED_ADDRESSES["Client C"]},
    )
    assert response.status_code == 302
    run = secrets.token_hex(3)

    with running_tools(monkeypatch) as tools:
        gate = demo_gate(live_server.url + "/reststroke/", tools)
        with running_agent(gate, run, wait_limit=0.3) as agent:
            agent.result(timeout=30)

    assert log_lines(caplog) == [
        "Étape 1, outil billing_list_late_invoices : yes",
        "Étape 2, outil billing_send_reminder : yes",
        "Étape 3, outil billing_send_reminder : yes",
        "Étape 4, outil billing_send_reminder : pending",
        "Étape 5, outil billing_send_reminder : yes",
    ]


def test_a_gate_that_does_not_answer_ends_the_run_with_one_line_and_exit_1(
    monkeypatch, caplog, closed_port
):
    caplog.set_level(logging.INFO, logger="langgraph_demo")
    url = f"http://127.0.0.1:{closed_port()}/mcp"
    monkeypatch.setattr(
        sys, "argv", ["langgraph_demo", "--agent", REMINDERS, "--gate-url", url]
    )

    with pytest.raises(SystemExit) as stopped:
        demo_main.main()

    assert stopped.value.code == 1
    assert log_lines(caplog) == [no_answer()]


@pytest.mark.django_db(transaction=True)
def test_a_stop_while_the_agent_waits_ends_the_run_with_a_log_line(
    live_server, monkeypatch, caplog
):
    caplog.set_level(logging.INFO, logger="langgraph_demo")
    call_command("seed_demo", verbosity=0)
    run = secrets.token_hex(3)

    with (
        running_tools(monkeypatch) as tools,
        http_demo_gate(live_server.url + "/reststroke/", tools) as gate,
        running_agent(gate.url, run, wait_limit=30) as agent,
    ):
        stop_from_inbox(waiting_reminder(run, "F-2026-008"))
        agent.result(timeout=30)

    # The poll that follows the stop gets the HTTP refusal of the gate, or the
    # stored refusal of the waiting call when it was already in flight.
    lines = log_lines(caplog)
    assert lines[:2] == [
        "Étape 1, outil billing_list_late_invoices : yes",
        "Étape 2, outil billing_send_reminder : yes",
    ]
    assert lines[2:] in (
        [gate_refusal()],
        [
            "Étape 3, outil billing_send_reminder : no, motif : agent_disabled",
            stopped(),
        ],
    )
    assert not Agent.objects.get(name=SECOND_AGENT).is_active


@pytest.mark.django_db(transaction=True)
def test_a_call_sent_after_a_stop_ends_the_run_with_a_log_line(
    live_server, monkeypatch, caplog
):
    caplog.set_level(logging.INFO, logger="langgraph_demo")
    call_command("seed_demo", verbosity=0)
    waiting = Call.objects.get(agent__name=SECOND_AGENT, status=CallStatus.PENDING)
    stops = []

    def line_then_stop(step, tool, given):
        line = step_line(step, tool, given)
        if not stops:
            stops.append(step)
            stop_from_inbox(waiting)
        return line

    monkeypatch.setattr(demo_main, "step_line", line_then_stop)

    with running_tools(monkeypatch) as tools:
        gate = demo_gate(live_server.url + "/reststroke/", tools)
        with running_agent(gate, secrets.token_hex(3), wait_limit=30) as agent:
            agent.result(timeout=30)

    assert log_lines(caplog) == [
        "Étape 1, outil billing_list_late_invoices : yes",
        "Étape 2, outil billing_send_reminder : no, motif : agent_disabled",
        stopped(),
    ]
