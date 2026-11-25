import asyncio
import logging
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest
from billing.models import CreditNote, Customer, Invoice
from demo_servers import DemoToolServer, tools_account
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

pytestmark = pytest.mark.django_db(transaction=True)

KEY = "demo-key-7f3a"
DEMO_DIR = Path(__file__).resolve().parent.parent / "demo"


@pytest.fixture
def invoice():
    user = get_user_model().objects.create_user("alice", password="x")
    customer = Customer.objects.create(name="Client A", account_manager=user)
    Customer.objects.create(name="Alpha", account_manager=user)
    return Invoice.objects.create(
        number="F-1",
        customer=customer,
        amount="100.00",
        due_date="2030-01-01",
        notes="note-7f3a",
    )


@pytest.fixture
def server(monkeypatch):
    with tools_account(monkeypatch) as (_, conninfo):
        server = DemoToolServer(KEY, conninfo)
        server.conninfo = conninfo
        with server:
            yield server


def call(server, tool, arguments, key=KEY):
    headers = {"Authorization": f"Bearer {key}"} if key else {}

    async def run():
        transport = StreamableHttpTransport(server.url, headers=headers)
        async with Client(transport) as client:
            return await client.call_tool(tool, arguments, raise_on_error=False)

    return asyncio.run(run())


def text(result):
    return "".join(block.text for block in result.content)


@pytest.mark.parametrize("key", [None, "wrong-key"])
def test_a_call_without_the_right_key_is_refused(server, invoice, key):
    result = call(
        server,
        "issue_credit_note",
        {"invoice": "F-1", "amount": "10", "reason": "r"},
        key=key,
    )

    assert result.is_error
    assert "non autorisé" in text(result)
    assert CreditNote.objects.count() == 0


def test_list_customer_names_gives_the_sorted_names(server, invoice):
    result = call(server, "list_customer_names", {})

    assert result.data == ["Alpha", "Client A"]


def test_read_invoice_note_gives_the_note(server, invoice):
    assert text(call(server, "read_invoice_note", {"invoice": "F-1"})) == "note-7f3a"


def test_an_unknown_invoice_is_a_tool_error(server, invoice):
    read = call(server, "read_invoice_note", {"invoice": "X"})
    issue = call(
        server, "issue_credit_note", {"invoice": "X", "amount": "10", "reason": "r"}
    )

    assert read.is_error
    assert "Facture inconnue : X" in text(read)
    assert issue.is_error
    assert "Facture inconnue : X" in text(issue)
    assert CreditNote.objects.count() == 0


def test_issue_credit_note_creates_one_row_with_no_person(server, invoice):
    result = call(
        server,
        "issue_credit_note",
        {"invoice": "F-1", "amount": "12.50", "reason": "reason-7f3a"},
    )

    note = CreditNote.objects.get()
    assert note.invoice_id == "F-1"
    assert str(note.amount) == "12.50"
    assert note.reason == "reason-7f3a"
    assert note.created_by is None
    assert text(result) == f"Avoir n° {note.pk} créé sur la facture F-1 : 12.50 €."


@pytest.mark.parametrize("amount", ["0", "-5", "1.234", "abc", "NaN", "Infinity"])
def test_a_bad_amount_is_refused(server, invoice, amount):
    result = call(
        server,
        "issue_credit_note",
        {"invoice": "F-1", "amount": amount, "reason": "r"},
    )

    assert result.is_error
    assert CreditNote.objects.count() == 0


def test_send_message_only_writes_a_log(server, invoice, caplog):
    with caplog.at_level(logging.INFO):
        result = call(
            server,
            "send_message",
            {"to": "x@example.org", "subject": "subject-7f3a", "body": "b"},
        )

    assert not result.is_error
    assert "aucun envoi réel" in text(result)
    assert "x@example.org" in caplog.text
    assert "subject-7f3a" in caplog.text
    assert Customer.objects.count() == 2
    assert Invoice.objects.count() == 1
    assert CreditNote.objects.count() == 0


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE billing_invoice SET notes = ''",
        "SELECT amount FROM billing_invoice",
        "SELECT reason FROM billing_creditnote",
        "SELECT username FROM accounts_user",
    ],
)
def test_the_account_reads_and_writes_only_what_the_tools_need(
    server, invoice, statement
):
    with (
        psycopg.connect(server.conninfo, autocommit=True) as conn,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        conn.execute(statement)


def test_the_account_command_runs_twice(monkeypatch):
    with tools_account(monkeypatch) as (role, _):
        call_command("demo_tools_account", role=role)


def test_the_account_command_needs_the_password(monkeypatch):
    monkeypatch.setenv("DEMO_TOOLS_DB_PASSWORD", "")

    with pytest.raises(CommandError):
        call_command("demo_tools_account", role="demo_tools_test_nopassword")


def run_module(*args, env=None, code=None):
    command = [sys.executable, *(["-c", code] if code else ["-m", "demo_tools"])]
    return subprocess.run(
        command + list(args),
        cwd=DEMO_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_a_missing_or_empty_key_file_stops_the_tools(tmp_path):
    empty = tmp_path / "empty.key"
    empty.write_text("")
    cases = {
        "no variable": {},
        "missing file": {"DEMO_TOOLS_KEY_FILE": str(tmp_path / "absent.key")},
        "empty file": {"DEMO_TOOLS_KEY_FILE": str(empty)},
    }
    for env in cases.values():
        result = run_module(env={**env, "PATH": "/usr/bin:/bin"})

        assert result.returncode != 0
        assert result.stderr.startswith("demo tools not started")


def test_the_demo_tools_import_no_django():
    code = (
        "import sys, demo_tools.server, demo_tools.__main__; "
        "sys.exit(1 if 'django' in sys.modules else 0)"
    )

    result = run_module(code=code)

    assert result.returncode == 0, result.stderr
