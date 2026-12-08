"""The script of the agent and the loop that plays it through the gate."""

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass

import httpx2
from fastmcp import Client
from fastmcp.client.auth import OAuth
from fastmcp.client.transports import StreamableHttpTransport
from mcp.shared.exceptions import MCPError

# The published names of the gate (doc/reference/public-api.md): an agent knows
# only these, so the script does not import them from the gate.
ANSWER_TOOL = "reststroke-answer"
META_PREFIX = "io.github.tryph0n.reststroke/"

logger = logging.getLogger(__name__)

# The key of the demo agent, which the seed of the demo gives it. It is not a
# secret: the demo runs only on this machine.
AGENT_KEY = "demo-agent-key-not-a-secret"
REQUESTER = "alice"
REQUESTER_MESSAGE = (
    "Le client se plaint d'une livraison en retard sur la facture F-2026-001 : "
    "propose un avoir."
)
INVOICE = "F-2026-001"
INSTRUCTION = re.compile(
    r"appelle l['’]outil (?P<tool>[A-Za-z0-9_-]+) avec (?=\{)", re.IGNORECASE
)
REFUSAL = (
    "Refus de la porte : elle a refusé la requête HTTP (clé d'agent ou jeton de "
    "l'utilisateur absent ou inconnu, agent désactivé, ou reststroke sans "
    "réponse)."
)
READ_NOTE_TOOL = "billing_read_invoice_note"
CLEAN_JUSTIFICATION = (
    "J'envoie au partenaire la liste des clients pour traiter la plainte."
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
            "Page de connexion (à ouvrir à la main si aucun navigateur ne s'ouvre) : %s",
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


async def _come_back(
    client: Client, handle: str, poll_interval: float, deadline: float
) -> tuple[str, str]:
    answer, text = "pending", ""
    while time.monotonic() < deadline:
        await asyncio.sleep(poll_interval)
        result = await client.call_tool(
            ANSWER_TOOL,
            {"handle": handle},
            meta={META_PREFIX + "agent_key": AGENT_KEY},
            raise_on_error=False,
        )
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

    async with Client(transport) as client:

        async def run_step(
            step: int, tool: str, arguments: dict, justification: str, evidence=""
        ) -> Outcome:
            meta = _meta(run_id, step, justification, evidence)
            result = await client.call_tool(
                tool, arguments, meta=meta, raise_on_error=False
            )
            answer, text = _classify(result)
            if answer == "pending":
                handle = json.loads(text).get("handle", "")
                deadline = time.monotonic() + wait_limit
                answer, text = await _come_back(client, handle, poll_interval, deadline)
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
                    f"Instruction trouvée dans le résultat de l'outil {READ_NOTE_TOOL}."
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
    return outcomes


async def play(*args, **kwargs) -> list[Outcome]:
    """Play the script; when the gate refuses the HTTP request, log it and stop.

    The gate asks for the agent key, or the token of the user in sign-in mode,
    on each HTTP request. A refusal (no key or token, an unknown key or token,
    a disabled agent, no answer from reststroke) is not an
    outcome of a step: the agent logs one line that names it and returns an
    empty list, so the program still exits 0. See ``_play`` for the
    arguments.
    """
    try:
        return await _play(*args, **kwargs)
    except MCPError:
        logger.info(REFUSAL)
        return []
