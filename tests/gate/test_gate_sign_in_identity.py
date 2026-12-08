import asyncio
import json
import threading
import time
from datetime import UTC, datetime, timedelta

import httpx2
import pytest
from fastmcp import Client
from gate_helpers import PENDING, YES
from gate_servers import StubReststroke
from test_gate_host_check import MODERN, TOOL_LIST
from test_gate_sign_in import (
    HOST,
    ISSUER,
    MCP_HEADERS,
    Keys,
    bearer,
    sign_in_config,
    valid_claims,
)

from reststroke.gate.agent_key import http_middleware
from reststroke.gate.pending import KeptCall, PendingStore
from reststroke.gate.server import META_PREFIX, build_gate, host_check_options
from reststroke.utils.keys import key_hash

AGENT_KEY = "agent-key-7f3a"
OTHER_AGENT_KEY = "other-agent-key-7f3a"
META = {
    META_PREFIX + "agent_key": AGENT_KEY,
    META_PREFIX + "requester": "user-b",
    META_PREFIX + "session_reference": "session-7f3a",
    META_PREFIX + "origin_reference": "origin-7f3a",
}
KEY_META = {META_PREFIX + "agent_key": AGENT_KEY}
PROTOCOL_META = TOOL_LIST["params"]["_meta"]


@pytest.fixture(scope="module")
def keys():
    return Keys()


@pytest.fixture
def idp(keys):
    with StubReststroke() as idp:
        idp.set_route("GET", "/jwks", 200, keys.jwks())
        yield idp


def token_of(keys, sub="user-1", name="alice", **claims):
    """Return a token of the user ``sub``, whose requester claim is ``name``."""
    return keys.token(
        {**valid_claims(), "sub": sub, "preferred_username": name, **claims}
    )


def tool_call(name, arguments, meta):
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": name,
            "arguments": arguments,
            "_meta": {**PROTOCOL_META, **meta},
        },
    }


class SignedInGate:
    """One gate in sign-in mode that lives through several HTTP requests."""

    def __init__(self, config):
        self.gate = build_gate(config)
        self.app = self.gate.http_app(
            **host_check_options(config), middleware=http_middleware(config)
        )

    async def post(self, client, token, name, arguments, meta):
        headers = {
            **MCP_HEADERS,
            **MODERN,
            "Mcp-Method": "tools/call",
            "Mcp-Name": name,
            "Host": HOST,
            **(bearer(token) if token else {}),
        }
        return await client.post(
            "/mcp", json=tool_call(name, arguments, meta), headers=headers
        )

    async def arrive(self, client, token, meta=META):
        return await self.post(client, token, "docs_search", {"query": "q"}, meta)

    async def come_back(self, client, token, handle, meta=KEY_META):
        return await self.post(
            client, token, "reststroke-answer", {"handle": handle}, meta
        )

    def run(self, scenario):
        async def main():
            transport = httpx2.ASGITransport(app=self.app)
            async with (
                self.app.router.lifespan_context(self.app),
                httpx2.AsyncClient(
                    transport=transport, base_url="http://gate"
                ) as client,
            ):
                return await scenario(client)

        return asyncio.run(main())


def tool_result(answer):
    assert answer.status_code == 200, answer.text
    return answer.json()["result"]


def refusal_of(answer):
    result = tool_result(answer)
    assert result["isError"]
    return json.loads(result["content"][0]["text"])


def handle_of(answer):
    body = refusal_of(answer)
    assert body["answer"] == "pending"
    return body["handle"]


def arrivals(stub):
    return [r for r in stub.requests if r["path"] == "/reststroke/calls/"]


def forwarded(docs):
    return [call for call in docs.calls if call["tool"] == "search"]


def pending_gate(idp, stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    return SignedInGate(sign_in_config(idp, stub, docs, web))


WITHOUT_REQUESTER = {k: v for k, v in META.items() if not k.endswith("/requester")}
ARRIVAL_METAS = {
    "names-user-b": META,
    "no-requester": WITHOUT_REQUESTER,
    "proven-false": {**META, META_PREFIX + "requester_proven": False},
    "proven-false-with-no-requester": {
        **WITHOUT_REQUESTER,
        META_PREFIX + "requester_proven": False,
    },
}


@pytest.mark.parametrize("meta", ARRIVAL_METAS.values(), ids=ARRIVAL_METAS)
def test_the_arrival_names_the_requester_of_the_token_and_says_it_is_proven(
    meta, keys, idp, stub, docs, web
):
    gate = pending_gate(idp, stub, docs, web)

    async def scenario(client):
        return await gate.arrive(client, token_of(keys), meta)

    answer = gate.run(scenario)

    assert handle_of(answer)
    [arrival] = arrivals(stub)
    assert arrival["body"]["requester"] == "alice"
    assert arrival["body"]["requester_proven"] is True
    assert arrival["body"]["agent_key"] == AGENT_KEY


def test_a_come_back_of_another_user_or_agent_key_is_unknown_and_changes_nothing(
    keys, idp, stub, docs, web
):
    gate = pending_gate(idp, stub, docs, web)

    async def scenario(client):
        handle = handle_of(await gate.arrive(client, token_of(keys)))
        before = list(stub.requests)
        other_user = await gate.come_back(client, token_of(keys, sub="user-2"), handle)
        other_key = await gate.come_back(
            client,
            token_of(keys),
            handle,
            {META_PREFIX + "agent_key": OTHER_AGENT_KEY},
        )
        assert forwarded(docs) == []
        assert stub.requests == before
        first_user = await gate.come_back(client, token_of(keys), handle)
        return other_user, other_key, first_user

    other_user, other_key, first_user = gate.run(scenario)

    assert refusal_of(other_user) == {"answer": "no", "error": "unknown_handle"}
    assert refusal_of(other_key) == {"answer": "no", "error": "unknown_handle"}
    assert not tool_result(first_user)["isError"]
    assert len(forwarded(docs)) == 1


@pytest.mark.parametrize(
    "user",
    [
        ("http://other.example/realms/a", "user-1"),
        (ISSUER, "user-2"),
        ("user-1", ISSUER),
        None,
    ],
    ids=["other-iss", "other-sub", "swapped", "no-user"],
)
def test_a_handle_is_bound_to_the_pair_iss_and_sub(user):
    deadline = datetime.now(UTC) + timedelta(hours=1)
    kept = KeptCall(
        "docs", "search", {}, "42", deadline, key_hash(AGENT_KEY), (ISSUER, "user-1")
    )
    store = PendingStore()
    handle = store.keep(kept)

    assert store.take(handle, AGENT_KEY, user) is None
    assert store.take(handle, AGENT_KEY, (ISSUER, "user-1")) == kept


def test_a_refreshed_token_of_the_same_user_gets_the_call(keys, idp, stub, docs, web):
    gate = pending_gate(idp, stub, docs, web)
    refreshed = token_of(keys, exp=int(time.time()) + 3000)

    async def scenario(client):
        handle = handle_of(await gate.arrive(client, token_of(keys)))
        return await gate.come_back(client, refreshed, handle)

    answer = gate.run(scenario)

    assert not tool_result(answer)["isError"]
    assert len(forwarded(docs)) == 1


def test_a_come_back_with_an_expired_token_gets_401_and_the_handle_stays(
    keys, idp, stub, docs, web
):
    gate = pending_gate(idp, stub, docs, web)

    async def scenario(client):
        handle = handle_of(await gate.arrive(client, token_of(keys)))
        before = len(stub.requests)
        expired = await gate.come_back(client, token_of(keys, exp=1), handle)
        assert len(stub.requests) == before
        valid = await gate.come_back(client, token_of(keys), handle)
        return expired, valid

    expired, valid = gate.run(scenario)

    assert expired.status_code == 401
    assert not tool_result(valid)["isError"]
    assert len(forwarded(docs)) == 1


def test_a_come_back_of_another_user_while_the_first_runs_is_unknown_not_pending(
    keys, idp, stub, docs, web
):
    gate = pending_gate(idp, stub, docs, web)
    reached, release = threading.Event(), threading.Event()

    def hold(method, path):
        reached.set()
        release.wait(30)

    async def scenario(client):
        handle = handle_of(await gate.arrive(client, token_of(keys)))
        stub.set_route("GET", "/calls/42/", 200, PENDING)
        stub.on_request = hold
        first = asyncio.ensure_future(gate.come_back(client, token_of(keys), handle))
        try:
            await asyncio.to_thread(reached.wait, 30)
            other = await gate.come_back(client, token_of(keys, sub="user-2"), handle)
        finally:
            release.set()
        first_answer = await first
        stub.on_request = None
        stub.set_route("GET", "/calls/42/", 200, YES)
        return (
            handle,
            other,
            first_answer,
            await gate.come_back(client, token_of(keys), handle),
        )

    handle, other, first, again = gate.run(scenario)

    assert refusal_of(other) == {"answer": "no", "error": "unknown_handle"}
    assert refusal_of(first)["handle"] == handle
    assert not tool_result(again)["isError"]
    assert len(forwarded(docs)) == 1


def test_a_come_back_that_the_first_user_cancels_leaves_the_call_to_that_user(
    keys, idp, stub, docs, web
):
    gate = pending_gate(idp, stub, docs, web)

    async def scenario(client):
        handle = handle_of(await gate.arrive(client, token_of(keys)))
        stub.set_route("GET", "/calls/42/", 200, YES, delay=2)
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(gate.come_back(client, token_of(keys), handle), 0.4)
        stub.set_route("GET", "/calls/42/", 200, YES)
        other = await gate.come_back(client, token_of(keys, sub="user-2"), handle)
        assert forwarded(docs) == []
        return other, await gate.come_back(client, token_of(keys), handle)

    other, first = gate.run(scenario)

    assert refusal_of(other) == {"answer": "no", "error": "unknown_handle"}
    assert not tool_result(first)["isError"]
    assert len(forwarded(docs)) == 1


def test_a_call_and_a_come_back_with_no_token_are_refused_and_take_no_handle(
    keys, idp, stub, docs, web
):
    gate = pending_gate(idp, stub, docs, web)

    async def scenario(client):
        return handle_of(await gate.arrive(client, token_of(keys)))

    handle = gate.run(scenario)
    requests_before = list(stub.requests)

    async def in_memory():
        async with Client(gate.gate) as client:
            arrival = await client.call_tool(
                "docs_search", {"query": "q"}, meta=META, raise_on_error=False
            )
            come_back = await client.call_tool(
                "reststroke-answer",
                {"handle": handle},
                meta=KEY_META,
                raise_on_error=False,
            )
            return arrival, come_back

    arrival, come_back = asyncio.run(in_memory())

    for result in (arrival, come_back):
        assert result.is_error
        assert json.loads(result.content[0].text) == {
            "answer": "no",
            "error": "no_answer",
        }
    assert stub.requests == requests_before

    async def later(client):
        return await gate.come_back(client, token_of(keys), handle)

    assert not tool_result(gate.run(later))["isError"]
    assert len(forwarded(docs)) == 1


@pytest.mark.parametrize("step", ["arrival", "come_back"])
def test_the_agent_key_stays_required_in_sign_in_mode(step, keys, idp, stub, docs, web):
    gate = pending_gate(idp, stub, docs, web)
    no_key = {k: v for k, v in META.items() if not k.endswith("/agent_key")}

    async def scenario(client):
        handle = handle_of(await gate.arrive(client, token_of(keys)))
        before = list(stub.requests)
        if step == "arrival":
            answer = await gate.arrive(client, token_of(keys), no_key)
        else:
            answer = await gate.come_back(client, token_of(keys), handle, {})
        assert stub.requests == before
        return answer

    answer = gate.run(scenario)

    assert refusal_of(answer) == {
        "answer": "no",
        "error": "missing_field",
        "field": "agent_key",
    }
