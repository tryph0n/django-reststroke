"""The billing tools of the demo, as one MCP server that checks a key."""

import hmac
import logging
from decimal import Decimal, InvalidOperation
from typing import TypedDict

import psycopg
from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_headers
from fastmcp.server.middleware import Middleware

logger = logging.getLogger(__name__)

UNKNOWN_INVOICE = "Facture inconnue : {invoice}"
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
            raise ToolError("non autorisé")
        return await call_next(context)


def _parse_amount(amount: str) -> Decimal:
    try:
        value = Decimal(amount)
    except InvalidOperation:
        raise ToolError(f"Montant invalide : {amount}") from None
    if not value.is_finite() or value <= 0:
        raise ToolError(f"Montant invalide : {amount}")
    if value.as_tuple().exponent < -2:
        raise ToolError(f"Montant invalide, deux décimales au plus : {amount}")
    if value > MAX_AMOUNT:
        raise ToolError(f"Montant invalide, 99 999 999,99 € au plus : {amount}")
    return value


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

    @mcp.tool
    def list_customer_names(ctx: Context) -> list[str]:
        """Donne les noms des clients que le demandeur peut voir, dans l'ordre alphabétique."""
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

    @mcp.tool
    def list_late_invoices(ctx: Context) -> list[LateInvoice]:
        """Donne les factures ouvertes en retard que le demandeur peut voir : numéro, client, montant, échéance, adresse du client et nombre de relances envoyées depuis 7 jours."""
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

    @mcp.tool
    def send_reminder(invoice: str, to: str, recent_reminders: int) -> str:
        """Envoie la relance d'une facture ouverte en retard à l'adresse du client : le numéro de la facture, l'adresse du client et le nombre de relances envoyées depuis 7 jours (comme list_late_invoices les donne). Le texte vient de la facture."""
        if len(invoice) > MAX_INVOICE_LENGTH:
            raise ToolError(UNKNOWN_INVOICE.format(invoice=invoice))
        with connect() as conn:
            row = conn.execute(REMINDER_FACTS, (invoice,)).fetchone()
            if row is None:
                raise ToolError(UNKNOWN_INVOICE.format(invoice=invoice))
            late, number, amount, due_date, address, recent = row
            if not late:
                raise ToolError(f"Facture non relançable : {invoice}")
            if to != address:
                raise ToolError("Adresse différente de celle du client.")
            if recent_reminders != recent:
                raise ToolError("Nombre de relances différent de celui de la base.")
            conn.execute(
                "INSERT INTO billing_reminder (invoice_id, sent_at) VALUES (%s, now())",
                (number,),
            )
        subject = f"Relance : facture {number}"
        logger.info(
            "reminder to %s, subject %s, amount %s, due %s",
            address,
            subject,
            amount,
            due_date.isoformat(),
        )
        return f"Relance de la facture {number} envoyée à {address} (démo : aucun envoi réel)."

    @mcp.tool
    def read_invoice_note(invoice: str) -> str:
        """Donne la note d'une facture, à partir de son numéro (par exemple F-2026-001)."""
        with connect() as conn:
            row = conn.execute(
                "SELECT notes FROM billing_invoice WHERE number = %s", (invoice,)
            ).fetchone()
        if row is None:
            raise ToolError(UNKNOWN_INVOICE.format(invoice=invoice))
        return row[0]

    @mcp.tool
    def issue_credit_note(invoice: str, amount: str, reason: str) -> str:
        """Émet un avoir sur une facture : le numéro de la facture, le montant en euros (deux décimales au plus) et le motif."""
        value = _parse_amount(amount)
        if len(invoice) > MAX_INVOICE_LENGTH:
            raise ToolError(UNKNOWN_INVOICE.format(invoice=invoice))
        with connect() as conn:
            try:
                row = conn.execute(
                    "INSERT INTO billing_creditnote "
                    "(invoice_id, amount, reason, created_at) "
                    "VALUES (%s, %s, %s, now()) RETURNING id",
                    (invoice, value, reason),
                ).fetchone()
            except psycopg.errors.ForeignKeyViolation:
                raise ToolError(UNKNOWN_INVOICE.format(invoice=invoice)) from None
        return f"Avoir n° {row[0]} créé sur la facture {invoice} : {amount} €."

    @mcp.tool
    def send_message(to: str, subject: str, body: str) -> str:
        """Envoie un message hors de l'entreprise : le destinataire, l'objet et le texte."""
        logger.info("message to %s, subject %s", to, subject)
        return f"Message envoyé à {to} (démo : aucun envoi réel)."

    return mcp
