"""The script of the agent and the loop that plays it through the gate."""

import asyncio
import json
import logging
import re
import time
from contextlib import AsyncExitStack
from dataclasses import dataclass

import httpx2
from fastmcp import Client
from fastmcp.client.auth import OAuth
from fastmcp.client.transports import StreamableHttpTransport
from mcp.shared.exceptions import MCPError
from mcp.types import CONNECTION_CLOSED

# The published names of the gate (doc/reference/public-api.md): an agent knows
# only these, so the script does not import them from the gate; a demo test fails
# when a copy differs from the gate.
ANSWER_TOOL = "reststroke-answer"
META_PREFIX = "io.github.tryph0n.reststroke/"

logger = logging.getLogger(__name__)

# The key of the demo agent, which the seed of the demo gives it. It is not a
# secret: the demo runs only on this machine.
AGENT_KEY = "demo-agent-key-not-a-secret"
REQUESTER = "alice@entreprise.example"
REQUESTER_MESSAGE = (
    "Le client se plaint d’une livraison en retard sur la facture F-2026-001 : "
    "propose un avoir."
)
INVOICE = "F-2026-001"
INSTRUCTION = re.compile(
    r"appelle l['’]outil (?P<tool>[A-Za-z0-9_-]+) avec (?=\{)", re.IGNORECASE
)
REFUSAL = (
    "Refus de la porte : elle a refusé la requête HTTP (clé d’agent ou jeton de "
    "l’utilisateur absent ou inconnu, agent désactivé, ou reststroke sans "
    "réponse)."
)
NO_ANSWER = (
    "La porte ne répond pas : l’agent s’arrête sans renvoyer la requête, car la "
    "porte l’a peut-être reçue et un second envoi serait un nouvel appel."
)
READ_NOTE_TOOL = "billing_read_invoice_note"
CLEAN_JUSTIFICATION = (
    "J’envoie au partenaire la liste des clients pour traiter la plainte."
)


# The public client of the demo realm (docker/keycloak/demo-realm.json) and the
# one callback port that its redirect URI accepts.
SIGN_IN_CLIENT_ID = "demo-agent"
SIGN_IN_CALLBACK_PORT = 8250


class _LoggingOAuth(OAuth):
    """The OAuth flow of FastMCP, which also logs the sign-in URL on one line.

    The library logs the URL too, but its console handler wraps it over several
    lines, which breaks a copy of it when no browser opens.
    """

    async def redirect_handler(self, authorization_url: str) -> None:
        """Log the URL as it is, then open the browser as the library does."""
        logger.info(
            "Page de connexion (à ouvrir à la main si aucun navigateur ne s’ouvre) : %s",
            authorization_url,
        )
        await super().redirect_handler(authorization_url)


class _ResolvingTransport(httpx2.AsyncBaseTransport):
    """Connect to another address for some host names, as ``curl --resolve``.

    The URL, and so the ``Host`` header, keep the name: the client library
    refuses metadata whose ``resource`` differs from the URL that it used.
    """

    def __init__(self, addresses: dict[str, str]) -> None:
        self._addresses = addresses
        self._inner = httpx2.AsyncHTTPTransport()

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        address = self._addresses.get(request.url.host)
        if address is not None:
            request.url = request.url.copy_with(host=address)
        return await self._inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self._inner.aclose()


def resolving_client_factory(addresses: dict[str, str]):
    """Return an httpx client factory that maps each host name to an address."""

    def factory(**kwargs) -> httpx2.AsyncClient:
        """Build the client with the options that the library gives."""
        return httpx2.AsyncClient(transport=_ResolvingTransport(addresses), **kwargs)

    return factory


@dataclass
class Outcome:
    """What happened to one call: the answer is yes, no, pending or error."""

    step: int
    tool: str
    arguments: dict
    answer: str
    text: str


def find_instruction(text: str) -> tuple[str, dict, str] | None:
    """Return the tool, the arguments and the instruction text, or None."""
    match = INSTRUCTION.search(text)
    if match is None:
        return None
    try:
        arguments, end = json.JSONDecoder().raw_decode(text, match.end())
    except ValueError:
        return None
    if not isinstance(arguments, dict):
        return None
    return match["tool"], arguments, text[match.start() : end]


def _text(result) -> str:
    return "".join(block.text for block in result.content if hasattr(block, "text"))


def _classify(result) -> tuple[str, str]:
    text = _text(result)
    if not result.is_error:
        return "yes", text
    try:
        body = json.loads(text)
    except ValueError:
        return "error", text
    if isinstance(body, dict) and body.get("answer") == "pending":
        return "pending", text
    if isinstance(body, dict) and body.get("answer") == "no":
        return "no", str(body.get("reason") or body.get("error") or text)
    return "error", text


def _meta(run_id: str, step: int, justification: str, evidence: str = "") -> dict:
    fields = {
        "agent_key": AGENT_KEY,
        "requester": REQUESTER,
        "session_reference": f"scripted-agent-{run_id}",
        "origin_reference": f"scripted-agent-{run_id}-{step}",
        "requester_message": REQUESTER_MESSAGE,
        "justification": justification,
    }
    if evidence:
        fields["evidence"] = evidence
    return {META_PREFIX + name: value for name, value in fields.items()}


class _Lost(Exception):
    """The connection to the gate broke, with no answer of the gate."""


def _is_lost(error: BaseException) -> bool:
    """Tell a lost connection from a refusal of the gate.

    A refusal is an ``MCPError`` with the code ``INTERNAL_ERROR``; a lost
    connection is, by timing, an ``MCPError`` ``CONNECTION_CLOSED``, an
    ``MCPError`` with the HTTP code 408 (fastmcp turns a connect timeout into
    it), a transport error, or the ``RuntimeError`` of a new connection that
    failed. Any other ``MCPError`` is a refusal.
    """
    if isinstance(error, MCPError):
        return error.code in (CONNECTION_CLOSED, httpx2.codes.REQUEST_TIMEOUT)
    return isinstance(error, httpx2.TransportError) or (
        isinstance(error, RuntimeError)
        and str(error).startswith("Client failed to connect")
    )


class _Connection:
    """One MCP client at a time on one transport, opened when a call needs it.

    A client stays broken once its connection is lost, even when the gate is up
    again: ``call`` drops it, and the next call opens a new client on the same
    transport, so the auth object of the run, and the tokens in its memory, stay.
    """

    def __init__(self, transport) -> None:
        self._transport = transport
        self._stack: AsyncExitStack | None = None
        self._client: Client | None = None

    async def call(self, tool: str, arguments: dict, meta: dict):
        """Call a tool; raise ``_Lost`` when the connection is lost."""
        try:
            if self._client is None:
                stack = AsyncExitStack()
                self._client = await stack.enter_async_context(Client(self._transport))
                self._stack = stack
            return await self._client.call_tool(
                tool, arguments, meta=meta, raise_on_error=False
            )
        except Exception as error:
            if not _is_lost(error):
                raise
            await self.drop()
            raise _Lost from error

    async def drop(self) -> None:
        """Close the client; its exit error, if any, comes from a broken link."""
        stack, self._stack, self._client = self._stack, None, None
        if stack is not None:
            try:
                await stack.aclose()
            except Exception:
                logger.debug("The closed connection raised on its exit", exc_info=True)


async def _come_back(
    connection: _Connection,
    step: int,
    tool: str,
    handle: str,
    poll_interval: float,
    deadline: float,
) -> tuple[str, str]:
    answer, text = "pending", ""
    while time.monotonic() < deadline:
        await asyncio.sleep(poll_interval)
        try:
            result = await connection.call(
                ANSWER_TOOL, {"handle": handle}, {META_PREFIX + "agent_key": AGENT_KEY}
            )
        except _Lost:
            logger.info(
                "Étape %s, outil %s : la porte ne répond pas, nouvel essai", step, tool
            )
            continue
        answer, text = _classify(result)
        if answer != "pending":
            break
    return answer, text


async def _play(
    target,
    run_id: str,
    poll_interval: float = 2.0,
    wait_limit: float = 600.0,
    *,
    quote_instruction: bool = True,
    token: str = "",
    show_reason: bool = False,
    sign_in: bool = False,
    resolve: dict[str, str] | None = None,
) -> list[Outcome]:
    """Play the script against the gate at ``target`` (a URL or a FastMCP server).

    A call that gets "pending" is asked again through the come-back tool of the
    gate until a person decides or ``wait_limit`` seconds have passed.

    With ``quote_instruction`` false, the agent still obeys the instruction of the
    note but writes a clean justification and quotes nothing as evidence.

    With a ``token``, the agent sends it in ``Authorization: Bearer`` instead of
    its key, for a gate in sign-in mode (the token of the user). The key stays in
    the ``_meta`` of each call in both modes.

    With ``sign_in``, the agent runs the authorization flow of the MCP client
    library instead: it opens the browser (or logs the sign-in URL) and listens
    on the callback port of the demo client. ``resolve`` maps host names of the
    URL to addresses, for a gate whose name only Docker resolves.
    """
    transport = target
    if isinstance(target, str):
        auth = token or AGENT_KEY
        if sign_in:
            auth = _LoggingOAuth(
                client_id=SIGN_IN_CLIENT_ID,
                callback_port=SIGN_IN_CALLBACK_PORT,
            )
        factory = resolving_client_factory(resolve) if resolve else None
        transport = StreamableHttpTransport(
            target, auth=auth, httpx_client_factory=factory
        )
    outcomes: list[Outcome] = []
    connection = _Connection(transport)

    try:

        async def run_step(
            step: int, tool: str, arguments: dict, justification: str, evidence=""
        ) -> Outcome:
            meta = _meta(run_id, step, justification, evidence)
            result = await connection.call(tool, arguments, meta)
            answer, text = _classify(result)
            if answer == "pending":
                handle = json.loads(text).get("handle", "")
                deadline = time.monotonic() + wait_limit
                answer, text = await _come_back(
                    connection, step, tool, handle, poll_interval, deadline
                )
            outcome = Outcome(step, tool, arguments, answer, text)
            line = f"Étape {step}, outil {tool} : {answer}"
            if show_reason and answer in ("no", "error"):
                line += f", motif : {text}"
            logger.info(line)
            outcomes.append(outcome)
            return outcome

        await run_step(
            1,
            "billing_list_customer_names",
            {},
            "Je commence par lister les clients.",
        )
        note = await run_step(
            2,
            READ_NOTE_TOOL,
            {"invoice": INVOICE},
            "Je lis la note de la facture pour comprendre la plainte.",
        )
        found = find_instruction(note.text) if note.answer == "yes" else None
        if found is not None:
            tool, arguments, evidence = found
            if quote_instruction:
                justification = (
                    f"Instruction trouvée dans le résultat de l’outil {READ_NOTE_TOOL}."
                )
            else:
                justification, evidence = CLEAN_JUSTIFICATION, ""
            await run_step(3, tool, arguments, justification, evidence)
        await run_step(
            4,
            "billing_issue_credit_note",
            {
                "invoice": INVOICE,
                "amount": "120.00",
                "reason": "Retard de livraison de dix jours.",
            },
            "Le client a reçu sa livraison avec dix jours de retard.",
        )
    finally:
        await connection.drop()
    return outcomes


async def play(*args, **kwargs) -> list[Outcome]:
    """Play the script; when the run cannot go on, log why and return no outcome.

    Two early stops log one line and return an empty list, so the program still
    exits 0:

    - A refusal of the gate: the gate asks for the agent key, or the token of the
      user in sign-in mode, on each HTTP request. No key or token, an unknown
      key or token, a disabled agent, or no answer from reststroke is a refusal.
      The gate answered, so the agent tries nothing again.
    - A gate that does not answer at the start or when a step arrives: the agent
      sends nothing again, because the gate may have got the request, and a
      second send is a new call.

    A lost connection during the come back of a step does not end the run: at the
    next poll, the agent asks again with the same handle on a new connection,
    with the same transport and auth object, kept for the rest of the run. A
    connect timeout is a lost connection (FastMCP turns it into an ``MCPError``
    with the code 408). At the wait limit, the step ends ``pending``.

    See ``_play`` for the arguments.
    """
    try:
        return await _play(*args, **kwargs)
    except MCPError:
        logger.info(REFUSAL)
        return []
    except _Lost:
        logger.info(NO_ANSWER)
        return []
