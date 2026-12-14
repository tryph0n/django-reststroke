"""The HTTP status of each error code, on each route that gives it (#504, ADR-004)."""

import json
import uuid

import pytest
from agents import agent_key, make_agent
from arrival_requests import arrival_body, arrived_call
from declarations import OPEN
from django.test import Client
from django.urls import reverse
from gate_keys import gate_client
from requesters import make_requester

from reststroke.models import Tool

pytestmark = pytest.mark.django_db

JSON = "application/json"
NO_CALL = str(uuid.uuid4())


@pytest.fixture
def pending_call():
    tool = Tool.objects.create(server="docs", name="search", arguments=OPEN)
    make_requester(tool)
    make_agent()
    return arrived_call()


def sent(route, *, args=None, method="POST", body=None, content_type=JSON):
    return route, args, method, body, content_type


def arrival(**changes):
    return sent("arrival", body=arrival_body(**changes))


def field(name):
    return {"error": "invalid_field", "field": name}


CASES = {
    "arrival-text-plain": (
        sent("arrival", body="{}", content_type="text/plain"),
        415,
        {"error": "unsupported_media_type"},
    ),
    "arrival-not-json": (
        sent("arrival", body="{not json"),
        400,
        {"error": "invalid_json"},
    ),
    "arrival-not-an-object": (
        sent("arrival", body="[]"),
        400,
        {"error": "invalid_json"},
    ),
    "arrival-nan": (
        sent("arrival", body='{"arguments": {"ratio": NaN}}'),
        400,
        {"error": "invalid_json"},
    ),
    "arrival-absent-key": (
        sent(
            "arrival",
            body={k: v for k, v in arrival_body().items() if k != "origin_reference"},
        ),
        422,
        field("origin_reference"),
    ),
    "arrival-wrong-type": (
        arrival(session_reference=7),
        422,
        field("session_reference"),
    ),
    "arrival-empty": (arrival(session_reference=""), 422, field("session_reference")),
    "arrival-too-long": (arrival(tool="t" * 256), 422, field("tool")),
    "arrival-invalid-character": (
        arrival(origin_reference="o\x00"),
        422,
        {"error": "invalid_character"},
    ),
    "arrival-unknown-agent": (
        arrival(agent_key=agent_key("nobody")),
        403,
        {"error": "unknown_agent"},
    ),
    "arrival-unknown-requester": (
        arrival(requester="nobody"),
        422,
        {"error": "unknown_requester"},
    ),
    "arrival-unknown-tool": (arrival(tool="missing"), 422, {"error": "unknown_tool"}),
    "answer-unknown-call": (
        sent("answer", args=[NO_CALL], method="GET"),
        404,
        {"error": "unknown_call"},
    ),
    "answer-malformed-call": (
        sent("answer", args=["not-an-id"], method="GET"),
        404,
        {"error": "unknown_call"},
    ),
    "forward-unknown-call": (
        sent("forward", args=[NO_CALL], body={}),
        404,
        {"error": "unknown_call"},
    ),
    "forward-text-plain": (
        sent("forward", args=[NO_CALL], body="", content_type="text/plain"),
        415,
        {"error": "unsupported_media_type"},
    ),
    "check-text-plain": (
        sent("agent_check", body="", content_type="text/plain"),
        415,
        {"error": "unsupported_media_type"},
    ),
    "check-not-json": (
        sent("agent_check", body="{"),
        400,
        {"error": "invalid_json"},
    ),
    "check-no-key": (sent("agent_check", body={}), 422, field("agent_key")),
    "check-unknown-key": (
        sent("agent_check", body={"agent_key": "nobody"}),
        403,
        {"error": "unknown_agent"},
    ),
    "outcome-text-plain": (
        sent("outcome", args=[NO_CALL], body="", content_type="text/plain"),
        415,
        {"error": "unsupported_media_type"},
    ),
    "outcome-not-json": (
        sent("outcome", args=[NO_CALL], body="{"),
        400,
        {"error": "invalid_json"},
    ),
    "outcome-unknown-outcome": (
        sent("outcome", args=[NO_CALL], body={"outcome": "unknown"}),
        422,
        field("outcome"),
    ),
    "outcome-unknown-call": (
        sent("outcome", args=[NO_CALL], body={"outcome": "succeeded"}),
        404,
        {"error": "unknown_call"},
    ),
    "outcome-not-open": (
        sent("outcome", args=["PENDING"], body={"outcome": "succeeded"}),
        409,
        {"error": "outcome_not_open"},
    ),
    "tools-text-plain": (
        sent("tools", body="", content_type="text/plain"),
        415,
        {"error": "unsupported_media_type"},
    ),
    "tools-not-json": (sent("tools", body="{"), 400, {"error": "invalid_json"}),
    "tools-no-server": (sent("tools", body={"tools": []}), 422, field("server")),
    "tools-not-a-list": (
        sent("tools", body={"server": "docs", "tools": "x"}),
        422,
        field("tools"),
    ),
    "tools-invalid-character": (
        sent("tools", body={"server": "docs\x00", "tools": []}),
        422,
        {"error": "invalid_character"},
    ),
    "notice-not-json": (
        sent("tools_refused", body="{"),
        400,
        {"error": "invalid_json"},
    ),
    "notice-no-server": (
        sent("tools_refused", body={"code": "status_400"}),
        422,
        field("server"),
    ),
    "notice-bad-code": (
        sent("tools_refused", body={"server": "docs", "code": "bad code"}),
        422,
        field("code"),
    ),
    "notice-invalid-character": (
        sent("tools_refused", body={"server": "docs\x00", "code": "status_400"}),
        422,
        {"error": "invalid_character"},
    ),
}


@pytest.mark.parametrize(("request_", "status", "answer"), CASES.values(), ids=CASES)
def test_each_error_code_has_its_status_on_each_route(
    pending_call, request_, status, answer
):
    route, args, method, body, content_type = request_
    args = [pending_call.pk if arg == "PENDING" else arg for arg in args or []]
    data = body if isinstance(body, str) or body is None else json.dumps(body)

    response = gate_client().generic(
        method, reverse(f"reststroke:{route}", args=args), data, content_type
    )

    assert (response.status_code, response.json()) == (status, answer)


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_a_request_without_the_key_of_a_gate_gets_401(method):
    response = Client().generic(method, reverse("reststroke:arrival"))

    assert (response.status_code, response.json()) == (
        401,
        {"error": "unknown_gate"},
    )
    assert response["WWW-Authenticate"] == 'Bearer realm="reststroke"'
