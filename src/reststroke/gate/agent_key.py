"""The check of the agent key on each HTTP request to the gate.

In key mode (no ``[sign_in]`` table in the config), the program of the agent
sends its key in ``Authorization: Bearer <key>`` on each HTTP request.
``AgentKeyMiddleware`` asks reststroke on each request, with no cache, so that
a disable or a new key acts at once (ADR-004, "The identity of the agent"). A
request passes only when reststroke says that the key is the key of an active
agent whose key has not ended; each other answer refuses it, so that the gate
fails closed and the refused request reaches no MCP session and no tool
server.
"""

import json
import logging

from reststroke.gate.client import (
    KEY_ACTIVE,
    KEY_DISABLED,
    KEY_ENDED,
    KEY_UNKNOWN,
    NO_ANSWER,
    check_agent_key,
)
from reststroke.gate.config import GateConfig
from reststroke.gate.revisions import (
    ASGIApp,
    Headers,
    Receive,
    RevisionMiddleware,
    Scope,
    Send,
)
from reststroke.utils.codes import AGENT_DISABLED, AGENT_KEY_ENDED
from reststroke.utils.log_fields import (
    Event,
    log_fields,
)

logger = logging.getLogger(__name__)

UNAUTHORIZED = "unauthorized"


def bearer_key(headers: Headers) -> str:
    """Return the key of the first ``Authorization`` header, or "" if it has none.

    Another scheme than ``Bearer`` and an empty key give "".
    """
    for name, value in headers:
        if name == b"authorization":
            scheme, _, key = value.decode("latin-1").partition(" ")
            if scheme.lower() == "bearer":
                return key.strip()
            return ""
    return ""


async def refuse(send: Send, status: int, error: str, *, challenge: bool) -> None:
    """Send a refusal with the JSON body ``{"error": error}``.

    With ``challenge``, add ``WWW-Authenticate: Bearer`` (RFC 6750, section 3).
    """
    body = json.dumps({"error": error}).encode()
    headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode()),
    ]
    if challenge:
        headers.append((b"www-authenticate", b"Bearer"))
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


class AgentKeyMiddleware:
    """Pass a request only when reststroke answers "yes" for its bearer key."""

    def __init__(self, app: ASGIApp, config: GateConfig) -> None:
        self.app = app
        self.config = config

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Ask reststroke about the key, then pass the request or refuse it."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        key = bearer_key(scope["headers"])
        if not key:
            logger.warning(
                "request refused: no agent key",
                extra=log_fields(Event.AGENT_KEY_MISSING),
            )
            await refuse(send, 401, UNAUTHORIZED, challenge=True)
            return
        verdict = await check_agent_key(self.config, key)
        if verdict == KEY_ACTIVE:
            await self.app(scope, receive, send)
        elif verdict == KEY_UNKNOWN:
            logger.warning(
                "request refused: reststroke refused the agent key",
                extra=log_fields(Event.AGENT_KEY_UNKNOWN),
            )
            await refuse(send, 401, UNAUTHORIZED, challenge=True)
        elif verdict == KEY_DISABLED:
            logger.warning(
                "request refused: the agent of the key is disabled",
                extra=log_fields(Event.AGENT_KEY_AGENT_DISABLED),
            )
            await refuse(send, 403, AGENT_DISABLED, challenge=False)
        elif verdict == KEY_ENDED:
            logger.warning(
                "request refused: the key of the agent has ended",
                extra=log_fields(Event.AGENT_KEY_ENDED),
            )
            await refuse(send, 403, AGENT_KEY_ENDED, challenge=False)
        else:
            logger.warning(
                "request refused: no answer from reststroke",
                extra=log_fields(Event.AGENT_KEY_NOT_CHECKED),
            )
            await refuse(send, 503, NO_ANSWER, challenge=False)


def http_middleware(config: GateConfig) -> list[tuple[type, tuple, dict]]:
    """Return the middleware list that the start passes to FastMCP.

    The key check comes first, so that a request with no valid key is read no
    further. In sign-in mode it does not run: the same header holds the token of
    the user, which the auth provider of the gate checks, and the check
    would refuse each token as an unknown agent key. The Starlette app of
    FastMCP reads each middleware as (class, args, kwargs), so the gate needs no
    import of Starlette.
    """
    middleware: list[tuple[type, tuple, dict]] = [(RevisionMiddleware, (), {})]
    if config.sign_in is None:
        middleware.insert(0, (AgentKeyMiddleware, (), {"config": config}))
    return middleware
