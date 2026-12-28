"""The check of the token of the user on each HTTP request to the gate.

In sign-in mode (``GateConfig.sign_in``), the program of the agent sends the
token that the authorization server gave to the user in ``Authorization:
Bearer <token>`` on each HTTP request, as MCP requires. ``SignInVerifier``
passes a token only when its signature, its issuer, its audience, its expiry,
its subject, its requester claim and its client ID all hold; each other token
gets HTTP 401, so that the gate fails closed and a refused request reaches no
MCP session and no tool server. The gate does not ask the authorization server
whether a token was revoked: a token stays valid until its ``exp``.
"""

import logging
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

import httpx2
from fastmcp.server.auth import RemoteAuthProvider
from fastmcp.server.auth.providers.jwt import JWTVerifier
from fastmcp.server.dependencies import get_access_token
from mcp.server.auth.provider import AccessToken

from reststroke.gate.config import MCP_SUFFIX, SignInConfig
from reststroke.utils.log_fields import (
    Event,
    log_fields,
)

logger = logging.getLogger(__name__)

JWKS_REFRESH_SECONDS = 30.0

# Set by the fetch of the keys when it fails, in the task of the request that
# made the fetch, so that this request logs one line with the reason.
_fetch_failure: ContextVar[bool] = ContextVar("fetch_failure", default=False)


def _text(value: Any) -> str:
    """Return ``value`` if it is a non-empty string, else ""."""
    return value if isinstance(value, str) else ""


class SignInVerifier(JWTVerifier):
    """Check a token with the checks of the library and the checks of the gate.

    The library checks the signature with a key of ``jwks_url`` and the
    algorithm ``RS256`` only (RFC 8725: the token does not choose how the gate
    checks it), the issuer and the audience (both given, because the library
    skips an empty one), ``exp`` when it is present, with no tolerance, and ``nbf``, at most 30 s
    ahead. The gate adds what the library does not check.

    When the fetch of the keys fails, the library logs it at DEBUG only and
    refuses the token; the gate logs one WARNING line with the reason. The
    library fetches the keys at most once each ``JWKS_REFRESH_SECONDS``, a failed
    fetch included.
    """

    def __init__(self, sign_in: SignInConfig) -> None:
        super().__init__(
            jwks_uri=sign_in.jwks_url,
            issuer=sign_in.issuer,
            audience=sign_in.audience,
            algorithm="RS256",
            jwks_refresh_interval=JWKS_REFRESH_SECONDS,
        )
        self.sign_in = sign_in
        self._last_fetch_failure = ""
        self._last_fetch_error_type = ""

    async def _fetch_jwks(self) -> dict[str, Any]:
        """Fetch the keys; on failure, log the reason at WARNING and raise again.

        A body that is not JSON raises ``json.JSONDecodeError``, one that is not
        UTF-8 raises ``UnicodeDecodeError`` (both ``ValueError``), and one nested
        deeper than the recursion limit raises ``RecursionError``, which the
        library does not catch: it becomes a ``ValueError`` so that the request
        gets 401, not 500. A body that is JSON but not a key set (a list, null,
        an object with no keys) is refused here, because the library would log
        it at DEBUG only.
        """
        try:
            keys = await super()._fetch_jwks()
            self._check_key_set(keys)
        except RecursionError as error:
            raise ValueError(self._fetch_failed(error)) from error
        except (httpx2.HTTPError, ValueError) as error:
            self._fetch_failed(error)
            raise
        self._last_fetch_failure = ""
        self._last_fetch_error_type = ""
        return keys

    @staticmethod
    def _check_key_set(body: Any) -> None:
        """Raise ``ValueError`` unless the body is an object with a non-empty "keys"."""
        if not (isinstance(body, dict) and body.get("keys")):
            raise ValueError("the body of the keys URL is not a key set")

    def _fetch_failed(self, error: Exception) -> str:
        """Remember and log a failed fetch; return its reason."""
        self._last_fetch_error_type = type(error).__name__
        self._last_fetch_failure = f"{self._last_fetch_error_type}: {error}"
        _fetch_failure.set(True)
        logger.warning(
            "request refused: the signing keys could not be fetched: %s",
            self._last_fetch_failure,
            extra=log_fields(
                Event.SIGNING_KEYS_FETCH_FAILED, error_type=self._last_fetch_error_type
            ),
        )
        return self._last_fetch_failure

    async def load_access_token(self, token: str) -> AccessToken | None:
        """Return the access token, or None when the gate refuses the token."""
        _fetch_failure.set(False)
        try:
            access = await super().load_access_token(token)
        except OverflowError:
            # The library runs int(exp), which raises on an infinite exp.
            logger.warning(
                "request refused: the token has an exp that is not finite",
                extra=log_fields(Event.TOKEN_EXP_NOT_FINITE),
            )
            return None
        if access is None:
            if _fetch_failure.get():
                return None
            logger.warning(
                "request refused: the token did not pass the library checks%s",
                self._fetch_note(),
                extra=log_fields(
                    Event.TOKEN_CHECKS_FAILED,
                    error_type=self._last_fetch_error_type or None,
                ),
            )
            return None
        refusal = self._refusal(access.claims)
        if refusal:
            reason_code, reason = refusal
            logger.warning(
                "request refused: the token has %s",
                reason,
                extra=log_fields(Event.TOKEN_CLAIMS_REFUSED, reason_code=reason_code),
            )
            return None
        return access

    def _fetch_note(self) -> str:
        """Return the last failed fetch of the keys, while no good fetch followed it."""
        if not self._last_fetch_failure:
            return ""
        return (
            f" (the last fetch of the signing keys failed: {self._last_fetch_failure})"
        )

    def _refusal(self, claims: dict[str, Any]) -> tuple[str, str] | None:
        """Return the short code and the text of what is wrong with the claims.

        The code is the value of ``reststroke_reason_code`` and the text is the
        text of the log line; the result is None when the gate accepts the claims.
        """
        if claims.get("exp") is None:
            return "no_exp", "no exp"
        if not _text(claims.get("sub")):
            return "no_sub", "no sub"
        if not _text(claims.get(self.sign_in.requester_claim)):
            return "no_requester_claim", "no requester claim"
        # The client ID is read from the claims: the library falls back to sub.
        client_id = claims["client_id"] if "client_id" in claims else claims.get("azp")
        if _text(client_id) not in self.sign_in.client_ids:
            return "client_id_not_allowed", "a client ID that is not allowed"
        return None


@dataclass(frozen=True)
class SignedIn:
    """The person that the checked token of the request names.

    ``user`` is the pair ``iss`` and ``sub``, which bounds a waiting call to
    its user; ``requester`` is the value of the claim ``requester_claim``.
    """

    user: tuple[str, str]
    requester: str


def signed_in(sign_in: SignInConfig) -> SignedIn | None:
    """Return the person of the checked token of this request, or None.

    None when no checked token reaches the request (the in-memory client sends
    no HTTP request) or when a claim is not a non-empty string: the caller then
    refuses, because the requester and the pair come only from the token.
    """
    access = get_access_token()
    if access is None:
        return None
    claims = access.claims
    issuer = _text(claims.get("iss"))
    subject = _text(claims.get("sub"))
    requester = _text(claims.get(sign_in.requester_claim))
    if not (issuer and subject and requester):
        return None
    return SignedIn((issuer, subject), requester)


def sign_in_provider(sign_in: SignInConfig) -> RemoteAuthProvider:
    """Return the auth provider of the gate in sign-in mode.

    It serves the protected resource metadata (RFC 9728) with ``resource`` equal
    to ``resource_url`` and ``authorization_servers`` equal to ``[issuer]``, and
    each 401 names that metadata. The provider adds the MCP path of the gate to
    its base URL, so it gets ``resource_url`` without its final ``/mcp``.

    It publishes ``sign_in.scopes`` as ``scopes_supported``. Left out, the
    provider publishes the required scopes of the verifier, an empty list. RFC
    9728 (section 3.2) says that a parameter with no value is omitted, so that
    list is out of the standard, and the MCP client SDK reads it as an empty
    selection and appends ``offline_access`` to it: the request asks for the
    scope ``" offline_access"``, with a blank, and the authorization server
    refuses it. With the field absent, the SDK asks for all the scopes of the
    server, which Keycloak refuses too. With ``openid``, the client asks for
    ``openid offline_access``. Sources: RFC 9728 sections 2 and 3.2; MCP
    2025-11-25, "Scope Selection Strategy".
    """
    base_url = sign_in.resource_url.removesuffix(MCP_SUFFIX)
    return RemoteAuthProvider(
        token_verifier=SignInVerifier(sign_in),
        authorization_servers=[sign_in.issuer],
        base_url=base_url,
        scopes_supported=list(sign_in.scopes),
    )
