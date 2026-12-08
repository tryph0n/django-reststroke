"""The check of the token of the user on each HTTP request to the gate (#370).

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
from typing import Any

from fastmcp.server.auth import RemoteAuthProvider
from fastmcp.server.auth.providers.jwt import JWTVerifier
from mcp.server.auth.provider import AccessToken

from reststroke.gate.config import SignInConfig

logger = logging.getLogger(__name__)

MCP_SUFFIX = "/mcp"


def _text(value: Any) -> str:
    """Return ``value`` if it is a non-empty string, else ""."""
    return value if isinstance(value, str) else ""


class SignInVerifier(JWTVerifier):
    """Check a token with the checks of the library and the checks of the gate.

    The library checks the signature with a key of ``jwks_url`` and the
    algorithm ``RS256`` only (RFC 8725: the token does not choose how the gate
    checks it), the issuer and the audience (both given, because the library
    skips an empty one), ``exp`` when it is present and ``nbf`` with 30 s of
    clock skew. The gate adds what the library does not check.
    """

    def __init__(self, sign_in: SignInConfig) -> None:
        super().__init__(
            jwks_uri=sign_in.jwks_url,
            issuer=sign_in.issuer,
            audience=sign_in.audience,
            algorithm="RS256",
        )
        self.sign_in = sign_in

    async def load_access_token(self, token: str) -> AccessToken | None:
        """Return the access token, or None when the gate refuses the token."""
        try:
            access = await super().load_access_token(token)
        except OverflowError:
            # The library runs int(exp), which raises on an infinite exp.
            logger.warning("request refused: the token has an exp that is not finite")
            return None
        if access is None:
            logger.warning("request refused: the token did not pass the library checks")
            return None
        reason = self._refusal(access.claims)
        if reason:
            logger.warning("request refused: the token has %s", reason)
            return None
        return access

    def _refusal(self, claims: dict[str, Any]) -> str:
        """Return what is wrong with the claims, or "" when the gate accepts them."""
        if claims.get("exp") is None:
            return "no exp"
        if not _text(claims.get("sub")):
            return "no sub"
        if not _text(claims.get(self.sign_in.requester_claim)):
            return "no requester claim"
        # The client ID is read from the claims: the library falls back to sub.
        client_id = claims["client_id"] if "client_id" in claims else claims.get("azp")
        if _text(client_id) not in self.sign_in.client_ids:
            return "a client ID that is not allowed"
        return ""


def sign_in_provider(sign_in: SignInConfig) -> RemoteAuthProvider:
    """Return the auth provider of the gate in sign-in mode.

    It serves the protected resource metadata (RFC 9728) with ``resource`` equal
    to ``resource_url`` and ``authorization_servers`` equal to ``[issuer]``, and
    each 401 names that metadata. The provider adds the MCP path of the gate to
    its base URL, so it gets ``resource_url`` without its final ``/mcp``.
    """
    base_url = sign_in.resource_url.removesuffix(MCP_SUFFIX)
    return RemoteAuthProvider(
        token_verifier=SignInVerifier(sign_in),
        authorization_servers=[sign_in.issuer],
        base_url=base_url,
    )
