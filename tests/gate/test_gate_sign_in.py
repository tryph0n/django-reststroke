import asyncio
import base64
import hmac
import json
import logging
import math
import time
from urllib.parse import urlsplit

import httpx2
import pytest
from gate_helpers import logged_fields, make_config
from gate_servers import StubReststroke
from joserfc import jwt
from joserfc.jwk import RSAKey
from starlette.testclient import TestClient
from test_gate_host_check import MODERN, TOOL_LIST, reached_nothing

from reststroke.gate import sign_in
from reststroke.gate.agent_key import http_middleware
from reststroke.gate.config import SignInConfig
from reststroke.gate.revisions import BODY_LIMIT
from reststroke.gate.server import build_gate, host_check_options

ISSUER = "http://idp.example/realms/a"
AUDIENCE = "reststroke-gate"
RESOURCE = "http://127.0.0.1:8100/mcp"
HOST = "127.0.0.1:8100"
MCP_HEADERS = {
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}
MISSING = object()


def valid_claims():
    now = int(time.time())
    return {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "exp": now + 600,
        "sub": "user-1",
        "preferred_username": "alice",
        "client_id": "agent-program",
    }


class Keys:
    """The signing keys that the stub authorization server serves, and a stranger."""

    def __init__(self):
        self.served = RSAKey.generate_key(2048, parameters={"kid": "served"})
        self.stranger = RSAKey.generate_key(2048, parameters={"kid": "served"})

    def jwks(self):
        return {"keys": [self.served.as_dict(private=False)]}

    def token(self, claims=None, key=None, kid="served"):
        claims = {
            name: value
            for name, value in (claims or valid_claims()).items()
            if value is not MISSING
        }
        header = {"alg": "RS256", "kid": kid}
        return jwt.encode(header, claims, key or self.served)


@pytest.fixture(scope="module")
def keys():
    return Keys()


@pytest.fixture
def idp(keys):
    with StubReststroke() as idp:
        idp.set_route("GET", "/jwks", 200, keys.jwks())
        yield idp


def sign_in_config(idp, stub, docs, web, **options):
    sign_in = SignInConfig(
        issuer=ISSUER,
        jwks_url=idp.url + "jwks",
        audience=AUDIENCE,
        resource_url=RESOURCE,
        requester_claim="preferred_username",
        client_ids=("agent-program",),
        scopes=("openid", "email"),
    )
    return make_config(stub.url, docs, web, sign_in=sign_in, **options)


def gate_app(config):
    return build_gate(config).http_app(
        **host_check_options(config), middleware=http_middleware(config)
    )


def send(config, message, auth, host=HOST, headers=None):
    headers = {**MCP_HEADERS, **MODERN, **auth, **(headers or {}), "Host": host}
    with TestClient(gate_app(config)) as client:
        return client.post("/mcp", json=message, headers=headers)


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def hs256_token(secret):
    def part(value):
        raw = json.dumps(value).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=")

    signing_input = (
        part({"alg": "HS256", "kid": "served"}) + b"." + part(valid_claims())
    )
    mac = hmac.new(secret.encode(), signing_input, "sha256").digest()
    return (signing_input + b"." + base64.urlsafe_b64encode(mac).rstrip(b"=")).decode()


def tool_names(answer):
    return {tool["name"] for tool in answer.json()["result"]["tools"]}


def reached_reststroke(stub):
    return [r for r in stub.requests if r["path"].endswith("/agents/check/")]


def test_a_valid_token_gets_the_tool_list(keys, idp, stub, docs, web):
    config = sign_in_config(idp, stub, docs, web)

    answer = send(config, TOOL_LIST, bearer(keys.token()))

    assert answer.status_code == 200
    assert "docs_search" in tool_names(answer)
    assert [r["path"] for r in idp.requests] == ["/reststroke/jwks"]
    assert not reached_reststroke(stub)


def test_a_token_naming_several_audiences_that_include_the_gate_passes(
    keys, idp, stub, docs, web
):
    config = sign_in_config(idp, stub, docs, web)
    claims = {**valid_claims(), "aud": ["another-gate", AUDIENCE]}

    answer = send(config, TOOL_LIST, bearer(keys.token(claims)))

    assert answer.status_code == 200
    assert "docs_search" in tool_names(answer)


def test_a_token_with_no_client_id_and_an_allowed_azp_passes(
    keys, idp, stub, docs, web
):
    config = sign_in_config(idp, stub, docs, web)
    claims = {**valid_claims(), "client_id": MISSING, "azp": "agent-program"}

    answer = send(config, TOOL_LIST, bearer(keys.token(claims)))

    assert answer.status_code == 200


def refused(overrides):
    return {**valid_claims(), **overrides}


REFUSED_CLAIMS = {
    "other-iss": refused({"iss": "http://other.example/realms/a"}),
    "iss-with-final-slash": refused({"iss": ISSUER + "/"}),
    "no-aud": refused({"aud": MISSING}),
    "other-aud": refused({"aud": "another-gate"}),
    "other-aud-list": refused({"aud": ["another-gate", "third-gate"]}),
    "past-exp": refused({"exp": 1}),
    "no-exp": refused({"exp": MISSING}),
    "infinite-exp": refused({"exp": math.inf}),
    "nan-exp": refused({"exp": math.nan}),
    "nbf-ahead": refused({"nbf": 4102444800}),
    "no-sub": refused({"sub": MISSING}),
    "empty-sub": refused({"sub": ""}),
    "no-requester": refused({"preferred_username": MISSING}),
    "empty-requester": refused({"preferred_username": ""}),
    "number-requester": refused({"preferred_username": 7}),
    "other-client-id": refused({"client_id": "other-program"}),
    "no-client-id-other-azp": refused({"client_id": MISSING, "azp": "other-program"}),
    "no-client-id-no-azp": refused({"client_id": MISSING}),
}


@pytest.fixture(
    params=[
        "no-header",
        "basic-scheme",
        "other-key-same-kid",
        "unknown-kid",
        "hs256-with-public-pem",
        *REFUSED_CLAIMS,
    ]
)
def refusal(request, keys):
    """Return the auth headers of one request that the gate must refuse."""
    case = request.param
    if case == "no-header":
        return {}
    if case == "basic-scheme":
        return {"Authorization": "Basic dXNlcjpwdw=="}
    if case == "other-key-same-kid":
        return bearer(keys.token(key=keys.stranger))
    if case == "unknown-kid":
        return bearer(keys.token(kid="not-served"))
    if case == "hs256-with-public-pem":
        return bearer(hs256_token(keys.served.as_pem(private=False).decode()))
    return bearer(keys.token(REFUSED_CLAIMS[case]))


def test_a_refused_token_gets_401_and_reaches_nothing(
    refusal, idp, stub, docs, web, caplog
):
    config = sign_in_config(idp, stub, docs, web)

    with caplog.at_level(logging.DEBUG):
        answer = send(config, TOOL_LIST, refusal)

    assert answer.status_code == 401
    challenge = answer.headers["WWW-Authenticate"]
    assert challenge.startswith("Bearer")
    assert "resource_metadata=" in challenge
    assert reached_nothing(stub, docs, web)
    for value in refusal.values():
        credential = value.partition(" ")[2]
        assert credential not in caplog.text
        assert credential.rpartition(".")[2] not in caplog.text


@pytest.mark.parametrize(
    ("case", "code", "text"),
    [
        ("no-exp", "no_exp", "the token has no exp"),
        ("no-sub", "no_sub", "the token has no sub"),
        ("no-requester", "no_requester_claim", "the token has no requester claim"),
        (
            "other-client-id",
            "client_id_not_allowed",
            "the token has a client ID that is not allowed",
        ),
    ],
)
def test_a_refused_claim_gives_its_short_code_and_its_text(
    case, code, text, keys, idp, stub, docs, web, caplog
):
    config = sign_in_config(idp, stub, docs, web)

    with caplog.at_level(logging.DEBUG):
        send(config, TOOL_LIST, bearer(keys.token(REFUSED_CLAIMS[case])))

    [record] = [
        r
        for r in caplog.records
        if getattr(r, "reststroke_event", None) == "token_claims_refused"
    ]
    assert record.getMessage() == f"request refused: {text}"
    assert logged_fields(caplog, "token_claims_refused") == [
        {
            "reststroke_event": "token_claims_refused",
            "reststroke_reason_code": code,
        }
    ]


def test_a_request_with_no_token_and_another_revision_gets_400_before_the_token_check(
    idp, stub, docs, web
):
    config = sign_in_config(idp, stub, docs, web)

    answer = send(config, TOOL_LIST, {}, headers={"MCP-Protocol-Version": "2025-01-01"})

    assert answer.status_code == 400
    assert answer.json()["error"]["code"] == -32022
    assert reached_nothing(stub, docs, web)


def test_a_request_with_no_token_and_a_body_over_the_limit_gets_401(
    idp, stub, docs, web
):
    config = sign_in_config(idp, stub, docs, web)
    message = {**TOOL_LIST, "padding": "x" * (BODY_LIMIT + 1)}

    answer = send(config, message, {})

    assert answer.status_code == 401
    assert reached_nothing(stub, docs, web)


def test_the_metadata_that_a_401_names_describes_the_gate(idp, stub, docs, web):
    config = sign_in_config(idp, stub, docs, web)
    with TestClient(gate_app(config)) as client:
        refusal = client.post(
            "/mcp", json=TOOL_LIST, headers={**MCP_HEADERS, **MODERN, "Host": HOST}
        )
        url = refusal.headers["WWW-Authenticate"].split('resource_metadata="')[1]
        path = urlsplit(url.split('"')[0]).path
        metadata = client.get(path, headers={"Host": HOST})

    assert metadata.status_code == 200
    assert metadata.json()["resource"] == RESOURCE
    assert metadata.json()["authorization_servers"] == [ISSUER]
    assert metadata.json()["scopes_supported"] == ["openid", "email"]


def test_a_come_back_with_no_token_gets_401_and_reaches_no_handle(idp, stub, docs, web):
    config = sign_in_config(idp, stub, docs, web)
    message = {
        **TOOL_LIST,
        "method": "tools/call",
        "params": {
            **TOOL_LIST["params"],
            "name": "reststroke-answer",
            "arguments": {"handle": "h-1"},
        },
    }

    answer = send(config, message, {}, headers={"Mcp-Method": "tools/call"})

    assert answer.status_code == 401
    assert reached_nothing(stub, docs, web)


def test_a_host_that_is_not_allowed_gets_421_and_the_keys_are_not_fetched(
    keys, idp, stub, docs, web
):
    config = sign_in_config(idp, stub, docs, web)

    answer = send(config, TOOL_LIST, bearer(keys.token()), host="evil.example")

    assert answer.status_code == 421
    assert not idp.requests


FETCH_FAILURES = {
    "error-status": ("HTTPStatusError", 500, {"error": "boom"}),
    "not-utf-8": ("UnicodeDecodeError", 200, b"\x80 not json"),
    "nested-too-deep": ("RecursionError", 200, b"[" * 200000),
    "not-a-key-set": ("not a key set", 200, {"issuer": ISSUER}),
    "not-an-object": ("not a key set", 200, []),
}


@pytest.mark.parametrize("failure", FETCH_FAILURES)
def test_a_failed_fetch_of_the_keys_gets_401_and_one_warning_with_the_reason(
    failure, keys, idp, stub, docs, web, caplog
):
    reason, status, body = FETCH_FAILURES[failure]
    idp.set_route("GET", "/jwks", status, body)
    config = sign_in_config(idp, stub, docs, web)
    token = keys.token()

    with caplog.at_level(logging.DEBUG):
        answer = send(config, TOOL_LIST, bearer(token))

    assert answer.status_code == 401
    assert reached_nothing(stub, docs, web)
    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert len(warnings) == 1
    assert "signing keys could not be fetched" in warnings[0]
    assert reason in warnings[0]
    assert token not in caplog.text
    assert token.rpartition(".")[2] not in caplog.text


def test_a_refusal_in_the_wait_after_a_failed_fetch_names_that_fetch(
    keys, idp, stub, docs, web, caplog
):
    idp.set_route("GET", "/jwks", 500, {"error": "boom"})
    config = sign_in_config(idp, stub, docs, web)
    headers = {**MCP_HEADERS, **MODERN, **bearer(keys.token()), "Host": HOST}

    with caplog.at_level(logging.WARNING), TestClient(gate_app(config)) as client:
        first = client.post("/mcp", json=TOOL_LIST, headers=headers)
        caplog.clear()
        second = client.post("/mcp", json=TOOL_LIST, headers=headers)

    assert (first.status_code, second.status_code) == (401, 401)
    assert len(idp.requests) == 1
    [line] = [r.getMessage() for r in caplog.records]
    assert "did not pass the library checks" in line
    assert "last fetch of the signing keys failed" in line
    assert "HTTPStatusError" in line


def test_a_request_that_the_caller_cancels_during_the_fetch_reaches_nothing(
    keys, idp, stub, docs, web, monkeypatch
):
    monkeypatch.setattr(sign_in, "JWKS_REFRESH_SECONDS", 0.5)
    config = sign_in_config(idp, stub, docs, web)
    headers = {**MCP_HEADERS, **MODERN, **bearer(keys.token()), "Host": HOST}
    idp.set_route("GET", "/jwks", 200, keys.jwks(), delay=3)

    async def scenario():
        app = gate_app(config)
        transport = httpx2.ASGITransport(app=app)
        async with (
            app.router.lifespan_context(app),
            httpx2.AsyncClient(transport=transport, base_url="http://gate") as client,
        ):
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(
                    client.post("/mcp", json=TOOL_LIST, headers=headers), 0.3
                )
            assert reached_nothing(stub, docs, web)
            idp.set_route("GET", "/jwks", 200, keys.jwks())
            within_the_wait = await client.post("/mcp", json=TOOL_LIST, headers=headers)
            await asyncio.sleep(0.6)
            after_the_wait = await client.post("/mcp", json=TOOL_LIST, headers=headers)
            return within_the_wait, after_the_wait

    within_the_wait, after_the_wait = asyncio.run(scenario())

    assert within_the_wait.status_code == 401
    assert after_the_wait.status_code == 200
    assert "docs_search" in tool_names(after_the_wait)
