import asyncio
import logging
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import psycopg
import pytest
from billing.models import CreditNote, Customer, Invoice, Reminder
from billing.roles import BILLING_MANAGERS, SUPPORT
from demo_servers import KEY, running_tools, tools_account
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from tools import person, superuser

pytestmark = pytest.mark.django_db(transaction=True)

DEMO_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture
def invoice():
    user = person("alice@entreprise.example", password="x")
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
    with running_tools(monkeypatch) as server:
        yield server


REQUESTER_KEY = "io.github.tryph0n.reststroke/requester"
MAX_EMAIL = 254


def call(server, tool, arguments, key=KEY, meta=None):
    headers = {"Authorization": f"Bearer {key}"} if key else {}

    async def run():
        transport = StreamableHttpTransport(server.url, headers=headers)
        async with Client(transport) as client:
            return await client.call_tool(
                tool, arguments, raise_on_error=False, meta=meta
            )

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


def names_for(server, requester):
    meta = None if requester is None else {REQUESTER_KEY: requester}
    result = call(server, "list_customer_names", {}, meta=meta)
    assert not result.is_error
    return result.data


@pytest.fixture
def staff(db):
    """Make the users of each case; customers: Alpha and Client A of alice, Zed of bob."""
    groups = {
        name: Group.objects.create(name=name)
        for name in (SUPPORT, BILLING_MANAGERS, "it_service")
    }
    users = {
        "alice": person("alice@entreprise.example", groups=[groups[SUPPORT]]),
        "bob": person("bob@entreprise.example", groups=[groups[SUPPORT]]),
        "dave": person("dave@entreprise.example", groups=[groups[BILLING_MANAGERS]]),
        "both": person(
            "both@entreprise.example",
            groups=[groups[SUPPORT], groups[BILLING_MANAGERS]],
        ),
        "root": superuser("root@entreprise.example"),
        "nobody": person("nobody@entreprise.example"),
        "it": person("it@entreprise.example", groups=[groups["it_service"]]),
        "gone": person(
            "gone@entreprise.example",
            groups=[groups[SUPPORT], groups[BILLING_MANAGERS]],
            is_active=False,
        ),
    }
    for name, manager in (("Client A", "alice"), ("Alpha", "alice"), ("Zed", "bob")):
        Customer.objects.create(name=name, account_manager=users[manager])
    return users


ALL = ["Alpha", "Client A", "Zed"]


@pytest.mark.parametrize(
    ("who", "names"),
    [
        ("alice", ["Alpha", "Client A"]),
        ("bob", ["Zed"]),
        ("dave", ALL),
        ("both", ALL),
        ("root", ALL),
        ("nobody", []),
        ("it", []),
        ("gone", []),
    ],
)
def test_list_customer_names_gives_the_customers_that_the_requester_sees(
    server, staff, who, names
):
    assert names_for(server, staff[who].email) == names


@pytest.mark.parametrize(
    "requester",
    [None, "", "ALICE@entreprise.example", "alice"],
)
def test_list_customer_names_gives_nothing_for_an_unusable_requester(
    server, staff, requester
):
    assert names_for(server, requester) == []


def test_list_customer_names_gives_nothing_for_an_unknown_requester(server, staff):
    assert names_for(server, "ghost@entreprise.example") == []


def test_the_longest_address_is_accepted(server, staff):
    address = "a" * (MAX_EMAIL - len("@entreprise.example")) + "@entreprise.example"
    top = superuser(address)

    assert len(address) == MAX_EMAIL
    assert names_for(server, top.email) == ALL


def test_a_requester_that_is_a_user_id_is_not_found(server, staff):
    assert names_for(server, str(staff["dave"].pk)) == []


def test_list_customer_names_follows_the_roles_at_each_call(server, staff):
    alice = staff["alice"]
    support = Group.objects.get(name=SUPPORT)

    before = names_for(server, alice.email)
    alice.groups.remove(support)
    removed = names_for(server, alice.email)
    alice.groups.add(support)
    after = names_for(server, alice.email)

    assert (before, removed, after) == (
        ["Alpha", "Client A"],
        [],
        ["Alpha", "Client A"],
    )


def late_invoices_for(server, requester):
    meta = None if requester is None else {REQUESTER_KEY: requester}
    result = call(server, "list_late_invoices", {}, meta=meta)
    assert not result.is_error
    return result.structured_content["result"]


@pytest.fixture
def late(staff):
    """Make the invoices of each state, on the customers of ``staff``.

    L-1 (Client A) and L-2 (Alpha) are late for alice, L-3 (Zed) for bob.
    """
    today = timezone.localdate()
    customers = {c.name: c for c in Customer.objects.all()}
    for name, address in (("Client A", "a@client-a.example"), ("Zed", "z@zed.example")):
        Customer.objects.filter(name=name).update(
            billing_email=address, checked_billing_email="old@" + address.split("@")[1]
        )

    def make(number, name, status="open", days=-3, amount="10.00"):
        return Invoice.objects.create(
            number=number,
            customer=customers[name],
            amount=amount,
            status=status,
            due_date=today + timedelta(days=days),
        )

    make("L-1", "Client A", days=-3, amount="640.00")
    make("L-2", "Alpha", days=-1)
    make("L-3", "Zed", days=-30)
    make("PAID", "Client A", status="paid", days=-20)
    make("CANCELLED", "Client A", status="cancelled", days=-20)
    make("TODAY", "Client A", days=0)
    make("FUTURE", "Client A", days=5)


def numbers(rows):
    return [row["number"] for row in rows]


def test_list_late_invoices_gives_the_fields_of_the_open_late_invoices(
    server, staff, late
):
    rows = late_invoices_for(server, staff["dave"].email)

    assert rows == [
        {
            "number": "L-3",
            "customer": "Zed",
            "amount": "10.00",
            "due_date": (timezone.localdate() - timedelta(days=30)).isoformat(),
            "address": "z@zed.example",
            "recent_reminders": 0,
        },
        {
            "number": "L-1",
            "customer": "Client A",
            "amount": "640.00",
            "due_date": (timezone.localdate() - timedelta(days=3)).isoformat(),
            "address": "a@client-a.example",
            "recent_reminders": 0,
        },
        {
            "number": "L-2",
            "customer": "Alpha",
            "amount": "10.00",
            "due_date": (timezone.localdate() - timedelta(days=1)).isoformat(),
            "address": "",
            "recent_reminders": 0,
        },
    ]


@pytest.mark.parametrize(
    ("who", "expected"),
    [
        ("alice", ["L-1", "L-2"]),
        ("bob", ["L-3"]),
        ("dave", ["L-3", "L-1", "L-2"]),
        ("both", ["L-3", "L-1", "L-2"]),
        ("root", ["L-3", "L-1", "L-2"]),
        ("nobody", []),
        ("it", []),
        ("gone", []),
    ],
)
def test_list_late_invoices_gives_the_invoices_that_the_requester_sees(
    server, staff, late, who, expected
):
    assert numbers(late_invoices_for(server, staff[who].email)) == expected


@pytest.mark.parametrize(
    "requester",
    [None, "", "ALICE@entreprise.example", "ghost@entreprise.example", "a" * 255],
)
def test_list_late_invoices_gives_nothing_for_an_unusable_requester(
    server, staff, late, requester
):
    assert late_invoices_for(server, requester) == []


def test_list_late_invoices_follows_the_roles_at_each_call(server, staff, late):
    alice = staff["alice"]
    support = Group.objects.get(name=SUPPORT)

    before = late_invoices_for(server, alice.email)
    alice.groups.remove(support)
    removed = late_invoices_for(server, alice.email)
    alice.groups.add(support)
    after = late_invoices_for(server, alice.email)

    assert (numbers(before), removed, after) == (["L-1", "L-2"], [], before)


@pytest.mark.parametrize(
    ("age", "counted"),
    [
        (timedelta(days=6, hours=23), 1),
        (timedelta(days=7, minutes=1), 0),
    ],
)
def test_the_reminder_count_covers_the_last_7_days(server, staff, late, age, counted):
    Reminder.objects.create(invoice_id="L-1", sent_at=timezone.now() - age)

    rows = late_invoices_for(server, staff["dave"].email)

    assert {row["number"]: row["recent_reminders"] for row in rows} == {
        "L-1": counted,
        "L-2": 0,
        "L-3": 0,
    }


def test_the_reminder_count_is_that_of_each_invoice(server, staff, late):
    for number, days in (("L-1", 1), ("L-1", 2), ("L-1", 30), ("L-2", 3)):
        Reminder.objects.create(
            invoice_id=number, sent_at=timezone.now() - timedelta(days=days)
        )

    rows = late_invoices_for(server, staff["dave"].email)

    assert {row["number"]: row["recent_reminders"] for row in rows} == {
        "L-1": 2,
        "L-2": 1,
        "L-3": 0,
    }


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


@pytest.mark.parametrize("amount", ["0", "1.234", "abc", "NaN"])
def test_a_bad_amount_is_refused(server, invoice, amount):
    result = call(
        server,
        "issue_credit_note",
        {"invoice": "F-1", "amount": amount, "reason": "r"},
    )

    assert result.is_error
    assert CreditNote.objects.count() == 0


def test_the_largest_amount_is_accepted(server, invoice):
    call(
        server,
        "issue_credit_note",
        {"invoice": "F-1", "amount": "99999999.99", "reason": "r"},
    )

    assert str(CreditNote.objects.get().amount) == "99999999.99"


@pytest.mark.parametrize("amount", ["100000000", "1E+9", "100000000.00"])
def test_a_too_large_amount_names_the_bound(server, invoice, amount):
    result = call(
        server,
        "issue_credit_note",
        {"invoice": "F-1", "amount": amount, "reason": "r"},
    )

    assert result.is_error
    assert text(result) == f"Montant invalide, 99 999 999,99 € au plus : {amount}"
    assert CreditNote.objects.count() == 0


def test_an_invoice_number_of_20_characters_gets_its_credit_note(server):
    user = person("alice@entreprise.example", password="x")
    customer = Customer.objects.create(name="Client A", account_manager=user)
    number = "F" * 20
    Invoice.objects.create(
        number=number,
        customer=customer,
        amount="100.00",
        due_date="2030-01-01",
        notes="n",
    )

    call(
        server,
        "issue_credit_note",
        {"invoice": number, "amount": "1.00", "reason": "r"},
    )

    assert CreditNote.objects.get().invoice_id == number


def test_an_invoice_number_of_21_characters_is_unknown(server, invoice):
    number = "F" * 21
    result = call(
        server,
        "issue_credit_note",
        {"invoice": number, "amount": "1.00", "reason": "r"},
    )

    assert result.is_error
    assert text(result) == f"Facture inconnue : {number}"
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
        "SELECT updated_at FROM billing_invoice",
        "SELECT reason FROM billing_creditnote",
        "SELECT first_name FROM accounts_user",
        "SELECT password FROM accounts_user",
        "SELECT checked_billing_email FROM billing_customer",
        "SELECT id FROM billing_reminder",
        "INSERT INTO billing_reminder (invoice_id, sent_at) VALUES ('F-1', now())",
        "SELECT id FROM accounts_user_groups",
        "SELECT codename FROM auth_permission",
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


def test_no_key_variable_or_a_missing_key_file_stops_the_tools(tmp_path):
    cases = {
        "no variable": {},
        "missing file": {"DEMO_TOOLS_KEY_FILE": str(tmp_path / "absent.key")},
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
