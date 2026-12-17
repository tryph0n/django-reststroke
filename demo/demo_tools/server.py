"""The billing tools of the demo, as one MCP server that checks a key."""

import hmac
import logging
from decimal import Decimal, InvalidOperation

import psycopg
from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_headers
from fastmcp.server.middleware import Middleware

logger = logging.getLogger(__name__)

UNKNOWN_INVOICE = "Facture inconnue : {invoice}"
MAX_AMOUNT = Decimal("99999999.99")
MAX_INVOICE_LENGTH = 20
REQUESTER_KEY = "io.github.tryph0n.reststroke/requester"
MAX_REQUESTER_LENGTH = 254
# The names of the groups of billing.roles, which this server cannot import.
SUPPORT = "support"
BILLING_MANAGERS = "billing_managers"

VISIBLE_CUSTOMERS = """
SELECT c.name FROM billing_customer c
WHERE EXISTS (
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
ORDER BY c.name
"""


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
