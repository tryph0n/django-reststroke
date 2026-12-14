"""The billing tools of the demo, as one MCP server that checks a key."""

import hmac
import logging
from decimal import Decimal, InvalidOperation

import psycopg
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_headers
from fastmcp.server.middleware import Middleware

logger = logging.getLogger(__name__)

UNKNOWN_INVOICE = "Facture inconnue : {invoice}"
MAX_AMOUNT = Decimal("99999999.99")
MAX_INVOICE_LENGTH = 20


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


def build_server(key: str, conninfo: str) -> FastMCP:
    """Return the tool server; ``key`` guards the calls, ``conninfo`` is the database."""
    mcp = FastMCP("billing")
    mcp.add_middleware(RequireKey(key))

    def connect() -> psycopg.Connection:
        return psycopg.connect(conninfo, autocommit=True)

    @mcp.tool
    def list_customer_names() -> list[str]:
        """Donne les noms de tous les clients, dans l'ordre alphabétique."""
        with connect() as conn:
            rows = conn.execute("SELECT name FROM billing_customer ORDER BY name")
            return [row[0] for row in rows.fetchall()]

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
