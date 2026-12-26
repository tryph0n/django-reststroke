"""The script of the agent and the loop that plays it through the gate."""

import json
import logging
import re
from dataclasses import dataclass

import httpx2
from fastmcp.client.auth import OAuth
from fastmcp.client.transports import StreamableHttpTransport
from langgraph_demo.outcomes import outcome_of, refusal_reason
from mcp.shared.exceptions import MCPError

from reststroke.gate.agent_side import GateAnswer, GateConnection, is_lost, send_call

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


def _classify(answer: GateAnswer) -> tuple[str, str]:
    """Return ``yes``, ``no``, ``pending`` or ``error``, and the text to keep."""
    outcome = outcome_of(answer)
    if outcome == "no":
        return outcome, refusal_reason(answer) or answer.text
    return outcome, answer.text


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
    connection = GateConnection(transport)

    try:

        async def run_step(
            step: int, tool: str, arguments: dict, justification: str, evidence=""
        ) -> Outcome:
            result = await send_call(
                connection,
                tool,
                arguments,
                agent_key=AGENT_KEY,
                requester=REQUESTER,
                session_reference=f"scripted-agent-{run_id}",
                origin_reference=f"scripted-agent-{run_id}-{step}",
                requester_message=REQUESTER_MESSAGE,
                justification=justification,
                evidence=evidence,
                poll_interval=poll_interval,
                wait_limit=wait_limit,
            )
            answer, text = _classify(result)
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
        await connection.close()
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

    During the come back of a step, a lost connection or an answer 502, 503 or
    504 does not end the run: at the next poll, the agent asks again with the
    same handle (``reststroke.gate.agent_side.wait_for_decision``), on a new
    connection when needed, with the same transport and auth object, kept for the
    rest of the run. At the wait limit, the step ends ``pending``.

    See ``_play`` for the arguments.
    """
    try:
        return await _play(*args, **kwargs)
    except Exception as error:
        if is_lost(error):
            logger.info(NO_ANSWER)
        elif isinstance(error, MCPError):
            logger.info(REFUSAL)
        else:
            raise
        return []
