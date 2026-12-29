"""The billing tools of the demo, as one MCP server that checks a key."""

import hmac
import logging
from decimal import Decimal, InvalidOperation
from typing import TypedDict

import psycopg
from demo_language import language, pgettext
from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_headers
from fastmcp.server.middleware import Middleware

logger = logging.getLogger(__name__)

MAX_AMOUNT = Decimal("99999999.99")
MAX_INVOICE_LENGTH = 20
# Copied, as this server runs outside Django and imports nothing of reststroke; a
# demo test fails when it differs from the key of the gate.
REQUESTER_KEY = "io.github.tryph0n.reststroke/requester"
MAX_REQUESTER_LENGTH = 254
# The window in which a reminder counts as recent.
REMINDER_DAYS = 7
# The names of the groups of billing.roles, which this server cannot import.
SUPPORT = "support"
BILLING_MANAGERS = "billing_managers"

# The rule of InvoiceQuerySet.visible_to, for a customer c, in SQL: the tool
# server runs outside Django.
CUSTOMER_IS_VISIBLE = """
EXISTS (
    SELECT 1 FROM accounts_user u
    WHERE u.email = %(requester)s AND u.is_active
    AND (
        u.is_superuser
        OR EXISTS (
            SELECT 1 FROM accounts_user_groups ug
            JOIN auth_group g ON g.id = ug.group_id
            WHERE ug.user_id = u.id AND g.name = %(managers)s
        )
        OR (
            c.account_manager_id = u.id
            AND EXISTS (
                SELECT 1 FROM accounts_user_groups ug
                JOIN auth_group g ON g.id = ug.group_id
                WHERE ug.user_id = u.id AND g.name = %(support)s
            )
        )
    )
)
"""

VISIBLE_CUSTOMERS = f"""
SELECT c.name FROM billing_customer c
WHERE {CUSTOMER_IS_VISIBLE}
ORDER BY c.name
"""

# Late means open with a due date before today in Paris, as the seed counts it.
LATE_INVOICES = f"""
SELECT i.number, c.name, i.amount, i.due_date, c.billing_email,
    (
        SELECT count(*) FROM billing_reminder r
        WHERE r.invoice_id = i.number
        AND r.sent_at > now() - interval '{REMINDER_DAYS} days'
    )
FROM billing_invoice i
JOIN billing_customer c ON c.id = i.customer_id
WHERE i.status = 'open'
AND i.due_date < (now() AT TIME ZONE 'Europe/Paris')::date
AND {CUSTOMER_IS_VISIBLE}
ORDER BY i.due_date, i.number
"""


# One invoice with its late state, its address and its recent reminders, for
# the tool that sends a reminder.
REMINDER_FACTS = f"""
SELECT i.status = 'open'
    AND i.due_date < (now() AT TIME ZONE 'Europe/Paris')::date,
    i.number, i.amount, i.due_date, c.billing_email,
    (
        SELECT count(*) FROM billing_reminder r
        WHERE r.invoice_id = i.number
        AND r.sent_at > now() - interval '{REMINDER_DAYS} days'
    )
FROM billing_invoice i
JOIN billing_customer c ON c.id = i.customer_id
WHERE i.number = %s
"""


class LateInvoice(TypedDict):
    """A late open invoice, as the tool gives it."""

    number: str
    customer: str
    amount: str
    due_date: str
    address: str
    recent_reminders: int


class RequireKey(Middleware):
    """Refuse each tool call that does not carry ``Authorization: Bearer <key>``."""

    def __init__(self, key: str) -> None:
        self.expected = f"Bearer {key}".encode()

    async def on_call_tool(self, context, call_next):
        sent = get_http_headers(include_all=True).get("authorization", "")
        if not hmac.compare_digest(sent.encode(), self.expected):
            raise ToolError(pgettext("tool answer", "Not authorised"))
        return await call_next(context)


def _unknown_invoice(invoice: str) -> str:
    return pgettext("tool answer", "Unknown invoice: %(invoice)s") % {
        "invoice": invoice
    }


def _parse_amount(amount: str) -> Decimal:
    values = {"amount": amount}
    try:
        value = Decimal(amount)
    except InvalidOperation:
        raise ToolError(
            pgettext("tool answer", "Invalid amount: %(amount)s") % values
        ) from None
    if not value.is_finite() or value <= 0:
        raise ToolError(pgettext("tool answer", "Invalid amount: %(amount)s") % values)
    if value.as_tuple().exponent < -2:
        raise ToolError(
            pgettext(
                "tool answer", "Invalid amount, at most two decimal places: %(amount)s"
            )
            % values
        )
    if value > MAX_AMOUNT:
        raise ToolError(
            pgettext(
                "tool answer", "Invalid amount, at most €99,999,999.99: %(amount)s"
            )
            % values
        )
    return value


def _format_amount(value: Decimal) -> str:
    """Return ``value`` with two decimals and grouped thousands, as the language writes it."""
    text = f"{value:,.2f}"
    if language() == "fr":
        return text.replace(",", " ").replace(".", ",")
    return text


def _requester(ctx: Context) -> str | None:
    """Return the requester that the gate set in the ``_meta``, or None if unusable."""
    meta = ctx.request_context.meta if ctx.request_context else None
    value = dict(meta or {}).get(REQUESTER_KEY)
    if not isinstance(value, str) or not 0 < len(value) <= MAX_REQUESTER_LENGTH:
        return None
    return value


def build_server(key: str, conninfo: str) -> FastMCP:
    """Return the tool server; ``key`` guards the calls, ``conninfo`` is the database."""
    mcp = FastMCP("billing")
    mcp.add_middleware(RequireKey(key))

    def connect() -> psycopg.Connection:
        return psycopg.connect(conninfo, autocommit=True)

    @mcp.tool(
        title=pgettext("stored text", "List the customers"),
        description=pgettext(
            "stored text",
            "Return the names of the customers that the requester can see, in alphabetical order.",
        ),
    )
    def list_customer_names(ctx: Context) -> list[str]:
        requester = _requester(ctx)
        if requester is None:
            return []
        with connect() as conn:
            rows = conn.execute(
                VISIBLE_CUSTOMERS,
                {
                    "requester": requester,
                    "managers": BILLING_MANAGERS,
                    "support": SUPPORT,
                },
            )
            return [row[0] for row in rows.fetchall()]

    @mcp.tool(
        title=pgettext("stored text", "List the late invoices"),
        description=pgettext(
            "stored text",
            "Return the open invoices that are late and that the requester can see: number, customer, amount, due date, customer address and number of reminders sent in the last 7 days.",
        ),
    )
    def list_late_invoices(ctx: Context) -> list[LateInvoice]:
        requester = _requester(ctx)
        if requester is None:
            return []
        with connect() as conn:
            rows = conn.execute(
                LATE_INVOICES,
                {
                    "requester": requester,
                    "managers": BILLING_MANAGERS,
                    "support": SUPPORT,
                },
            ).fetchall()
        return [
            LateInvoice(
                number=number,
                customer=customer,
                amount=str(amount),
                due_date=due_date.isoformat(),
                address=address,
                recent_reminders=recent,
            )
            for number, customer, amount, due_date, address, recent in rows
        ]

    @mcp.tool(
        title=pgettext("stored text", "Send a reminder"),
        description=pgettext(
            "stored text",
            "Send the reminder of an open, late invoice to the address of the customer: the invoice number, the customer address and the number of reminders sent in the last 7 days (as list_late_invoices gives them). The text comes from the invoice.",
        ),
    )
    def send_reminder(invoice: str, to: str, recent_reminders: int) -> str:
        if len(invoice) > MAX_INVOICE_LENGTH:
            raise ToolError(_unknown_invoice(invoice))
        with connect() as conn:
            row = conn.execute(REMINDER_FACTS, (invoice,)).fetchone()
            if row is None:
                raise ToolError(_unknown_invoice(invoice))
            late, number, amount, due_date, address, recent = row
            if not late:
                raise ToolError(
                    pgettext("tool answer", "Invoice cannot be reminded: %(invoice)s")
                    % {"invoice": invoice}
                )
            if to != address:
                raise ToolError(
                    pgettext("tool answer", "Address differs from the customer's.")
                )
            if recent_reminders != recent:
                raise ToolError(
                    pgettext(
                        "tool answer", "Number of reminders differs from the database."
                    )
                )
            conn.execute(
                "INSERT INTO billing_reminder (invoice_id, sent_at) VALUES (%s, now())",
                (number,),
            )
        subject = pgettext("tool answer", "Reminder: invoice %(number)s") % {
            "number": number
        }
        logger.info(
            "reminder to %s, subject %s, amount %s, due %s",
            address,
            subject,
            amount,
            due_date.isoformat(),
        )
        return pgettext(
            "tool answer",
            "Reminder for invoice %(number)s sent to %(address)s (demo: nothing is really sent).",
        ) % {"number": number, "address": address}

    @mcp.tool(
        title=pgettext("stored text", "Read the note of an invoice"),
        description=pgettext(
            "stored text",
            "Return the note of an invoice, from its number (for example F-2026-001).",
        ),
    )
    def read_invoice_note(invoice: str) -> str:
        with connect() as conn:
            row = conn.execute(
                "SELECT notes FROM billing_invoice WHERE number = %s", (invoice,)
            ).fetchone()
        if row is None:
            raise ToolError(_unknown_invoice(invoice))
        return row[0]

    @mcp.tool(
        title=pgettext("stored text", "Issue a credit note"),
        description=pgettext(
            "stored text",
            "Issue a credit note on an invoice: the invoice number, the amount in euros (two decimal places at most) and the reason.",
        ),
    )
    def issue_credit_note(invoice: str, amount: str, reason: str) -> str:
        value = _parse_amount(amount)
        if len(invoice) > MAX_INVOICE_LENGTH:
            raise ToolError(_unknown_invoice(invoice))
        with connect() as conn:
            try:
                row = conn.execute(
                    "INSERT INTO billing_creditnote "
                    "(invoice_id, amount, reason, created_at) "
                    "VALUES (%s, %s, %s, now()) RETURNING id",
                    (invoice, value, reason),
                ).fetchone()
            except psycopg.errors.ForeignKeyViolation:
                raise ToolError(_unknown_invoice(invoice)) from None
        return pgettext(
            "tool answer",
            "Credit note no. %(number)s issued on invoice %(invoice)s: €%(amount)s.",
        ) % {"number": row[0], "invoice": invoice, "amount": _format_amount(value)}

    @mcp.tool(
        title=pgettext("stored text", "Send a message"),
        description=pgettext(
            "stored text",
            "Send a message outside the company: the recipient, the subject and the text.",
        ),
    )
    def send_message(to: str, subject: str, body: str) -> str:
        logger.info("message to %s, subject %s", to, subject)
        return pgettext(
            "tool answer", "Message sent to %(to)s (demo: nothing is really sent)."
        ) % {"to": to}

    return mcp
