import asyncio
import json
from collections import deque

import pytest
from gate_helpers import initialize_message

from reststroke.gate.revisions import (
    BODY_LIMIT,
    MODERN_REVISION,
    SESSION_REVISION,
    RevisionMiddleware,
)


def through_middleware(headers, messages):
    """Run RevisionMiddleware on a POST, with no library behind it.

    Return what the app behind it got (empty if it was not called) and what the
    middleware sent.
    """
    incoming = deque(messages)
    seen = {}
    sent = []

    async def receive():
        return incoming.popleft() if incoming else {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    async def app(scope, receive, send):
        read = len(messages) - len(incoming)
        seen.update(read=read, headers=scope["headers"], messages=[])
        more = True
        while more:
            message = await receive()
            seen["messages"].append(message)
            more = message.get("more_body", False)

    scope = {"type": "http", "method": "POST", "headers": headers}
    asyncio.run(RevisionMiddleware(app)(scope, receive, send))
    return seen, sent


def body_part(body, more=False):
    return {"type": "http.request", "body": body, "more_body": more}


MEBIBYTE = 1024 * 1024


@pytest.mark.parametrize(
    ("headers", "messages", "read"),
    [
        # A declared length over the limit, with one byte sent: nothing read.
        ([(b"content-length", b"50000000")], [body_part(b"{", more=True)], 0),
        # A body in parts with no length: read up to the part that passes it.
        (
            [],
            [body_part(b" " * MEBIBYTE, more=True)] * 6 + [body_part(b"")],
            BODY_LIMIT // MEBIBYTE + 1,
        ),
    ],
    ids=["declared", "in-parts"],
)
def test_a_body_over_the_limit_passes_unchanged(headers, messages, read):
    seen, sent = through_middleware(headers, messages)

    assert seen["read"] == read
    assert seen["headers"] == headers
    assert seen["messages"][: len(messages)] == messages
    assert sent == []


DEEP = (
    b'{"jsonrpc":"2.0","id":1,"method":"initialize","params":'
    + b"[" * 200_000
    + b"]" * 200_000
    + b"}"
)


@pytest.mark.parametrize(
    "body",
    [
        json.dumps(initialize_message([])).encode(),
        DEEP,
    ],
    ids=["list", "deep"],
)
def test_a_body_that_the_gate_cannot_use_passes_unchanged(body):
    seen, _ = through_middleware([], [body_part(body)])

    assert seen["headers"] == []
    assert seen["messages"] == [body_part(body)]


def test_initialize_offers_the_session_revision_with_no_mcp_list():
    # A revision that mcp does not know, and no library behind the middleware.
    body = json.dumps(initialize_message("2099-01-01")).encode()

    seen, _ = through_middleware(
        [(b"content-length", str(len(body)).encode())], [body_part(body)]
    )

    (message,) = seen["messages"]
    assert json.loads(message["body"])["params"]["protocolVersion"] == SESSION_REVISION
    assert seen["headers"] == [(b"content-length", str(len(message["body"])).encode())]


def test_a_revision_header_outside_the_gate_list_reaches_no_app():
    # A revision that mcp does not know, and no library behind the middleware.
    seen, sent = through_middleware(
        [(b"mcp-protocol-version", b"2099-01-01")], [body_part(b"{}")]
    )

    assert seen == {}
    start, body = sent
    assert start["status"] == 400
    assert json.loads(body["body"]) == {
        "jsonrpc": "2.0",
        "id": None,
        "error": {
            "code": -32022,
            "message": "Unsupported protocol version",
            "data": {"supported": [MODERN_REVISION], "requested": "2099-01-01"},
        },
    }


def sent_initialize(revision, name, size=None):
    """Return an initialize body, compact, UTF-8, padded to ``size`` bytes."""
    message = initialize_message(revision)
    message["params"]["clientInfo"]["name"] = name
    body = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode()
    if size is not None:
        message["params"]["clientInfo"]["name"] = name + "a" * (size - len(body))
        body = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode()
    return body


def test_a_rewritten_initialize_keeps_text_outside_ascii_as_long_as_sent():
    # 1 925 000 "é" are 3.85 MB in UTF-8 and 11.55 MB as JSON escapes.
    body = sent_initialize("2025-06-18", "é" * 1_925_000)
    assert len(body) < BODY_LIMIT

    seen, sent = through_middleware(
        [(b"content-length", str(len(body)).encode())], [body_part(body)]
    )

    assert sent == []
    (message,) = seen["messages"]
    assert json.loads(message["body"])["params"]["protocolVersion"] == SESSION_REVISION
    assert len(message["body"]) <= len(body)
    assert seen["headers"] == [(b"content-length", str(len(message["body"])).encode())]


def test_a_rewritten_initialize_over_the_limit_gets_413_and_reaches_no_app():
    body = sent_initialize("a", "", size=BODY_LIMIT - 1)
    assert len(body) < BODY_LIMIT

    seen, sent = through_middleware([], [body_part(body)])

    assert seen == {}
    start, answer = sent
    assert start["status"] == 413
    assert answer["body"] == b"Request body too large"


def test_a_rewritten_initialize_keeps_a_lone_surrogate():
    body = (
        b'{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":'
        b'"2025-06-18","clientInfo":{"name":"\\ud800\\u00e9"}}}'
    )

    seen, sent = through_middleware([], [body_part(body)])

    assert sent == []
    (message,) = seen["messages"]
    params = json.loads(message["body"])["params"]
    assert params["protocolVersion"] == SESSION_REVISION
    assert params["clientInfo"]["name"] == "\ud800é"
