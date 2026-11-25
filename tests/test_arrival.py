import json
import urllib.request

import pytest
from django.contrib.auth import get_user_model
from django.db import DatabaseError
from django.test import Client
from django.urls import reverse

from reststroke.models import Agent, AgentSession, AuditEntry, Call, Tool
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

BODY = {
    "agent": "assistant",
    "requester": "requester",
    "server": "docs",
    "tool": "search",
    "arguments": {
        "query": "été",
        "limit": 10,
        "ratio": 1.5,
        "big": 1e16,
        "filters": {"tags": ["a", "b"], "exact": True, "after": None},
    },
    "requester_message": "text-message-7f3a",
    "justification": "text-justification-7f3a",
    "evidence": "text-evidence-7f3a",
    "session_reference": "session-1",
    "origin_reference": "origin-1",
}
REQUIRED = {
    key: BODY[key]
    for key in (
        "agent",
        "requester",
        "server",
        "tool",
        "session_reference",
        "origin_reference",
    )
}


@pytest.fixture
def gate():
    return Client(enforce_csrf_checks=True)


@pytest.fixture
def url():
    return reverse("reststroke:arrival")


@pytest.fixture
def agent():
    return Agent.objects.create(name="assistant")


@pytest.fixture
def other_agent():
    return Agent.objects.create(name="other-agent")


@pytest.fixture
def requester():
    return get_user_model().objects.create_user("requester")


@pytest.fixture
def tool():
    return Tool.objects.create(server="docs", name="search")


@pytest.fixture
def known(agent, other_agent, requester, tool):
    return agent


def send(gate, url, body):
    return gate.post(url, body, content_type="application/json")


def without(key):
    return {name: value for name, value in BODY.items() if name != key}


def assert_nothing_stored():
    assert not Call.objects.exists()
    assert not AgentSession.objects.exists()
    assert not AuditEntry.objects.exists()


def test_a_call_arrives_as_pending_with_all_its_fields(gate, url, known):
    response = send(gate, url, BODY)

    call = Call.objects.get()
    assert response.status_code == 201
    assert response["Content-Type"] == "application/json"
    assert response.json() == {"call": str(call.pk), "answer": "pending"}
    assert call.agent.name == "assistant"
    assert call.requester.get_username() == "requester"
    assert call.tool == Tool.objects.get(server="docs", name="search")
    assert call.tool_name == "search"
    assert call.server_name == "docs"
    assert call.arguments == json.loads(json.dumps(BODY["arguments"]))
    assert call.requester_message == "text-message-7f3a"
    assert call.justification == "text-justification-7f3a"
    assert call.evidence == "text-evidence-7f3a"
    assert call.session.reference == "session-1"
    assert call.session.agent == call.agent
    assert call.origin_reference == "origin-1"
    assert call.status == CallStatus.PENDING
    assert call.deadline is None
    assert call.rights_class == ""
    assert len(call.fingerprint) == 64
    assert call.fingerprint == call.compute_fingerprint()
    entry = AuditEntry.objects.get()
    assert entry.call == call
    assert entry.actor is None
    assert entry.rule == ""
    assert entry.old_status == ""
    assert entry.new_status == "pending"
    assert entry.reason_code == ""
    assert entry.fingerprint == ""


def test_only_the_required_keys_are_enough(gate, url, known):
    response = send(gate, url, REQUIRED)

    call = Call.objects.get()
    assert response.status_code == 201
    assert call.arguments == {}
    assert call.requester_message == ""
    assert call.justification == ""
    assert call.evidence == ""


def test_an_unknown_key_is_ignored(gate, url, known):
    response = send(gate, url, {**BODY, "unknown-key": "value"})

    assert response.status_code == 201
    assert response.json()["answer"] == "pending"


def test_the_same_agent_and_session_reference_give_one_session(
    gate, url, known, other_agent
):
    send(gate, url, BODY)
    send(gate, url, BODY)

    session = AgentSession.objects.get()
    assert list(Call.objects.values_list("session", flat=True)) == [session.pk] * 2

    send(gate, url, {**BODY, "agent": "other-agent"})

    assert AgentSession.objects.count() == 2
    assert AgentSession.objects.get(agent=other_agent).reference == "session-1"


def test_two_identical_calls_are_two_calls(gate, url, known):
    first = send(gate, url, BODY).json()["call"]
    second = send(gate, url, BODY).json()["call"]

    assert first != second
    calls = Call.objects.all()
    assert [call.status for call in calls] == [CallStatus.PENDING] * 2
    assert len({call.fingerprint for call in calls}) == 1
    assert AuditEntry.objects.count() == 2


NOBODY = [
    ("agent", "nobody", "unknown_agent"),
    ("requester", "nobody", "unknown_requester"),
    ("tool", "missing", "unknown_tool"),
    ("server", "web", "unknown_tool"),
]
INVALID = (
    [("session_reference", None), ("origin_reference", None)]
    + [(key, "") for key in ("session_reference", "origin_reference")]
    + [(key, "x" * 256) for key in ("session_reference", "origin_reference")]
    + [
        ("agent", None),
        ("arguments", [1]),
        ("justification", 5),
        ("requester", True),
    ]
)


@pytest.mark.parametrize(("key", "value", "code"), NOBODY)
def test_an_unknown_agent_requester_or_tool_stores_nothing(
    gate, url, known, key, value, code
):
    response = send(gate, url, {**BODY, key: value})

    assert response.status_code == 400
    assert response.json() == {"error": code}
    assert_nothing_stored()


@pytest.mark.parametrize(("key", "value"), INVALID)
def test_an_invalid_field_stores_nothing(gate, url, known, key, value):
    body = without(key) if value is None else {**BODY, key: value}

    response = send(gate, url, body)

    assert response.status_code == 400
    assert response.json() == {"error": "invalid_field", "field": key}
    assert_nothing_stored()


def test_the_keys_are_checked_before_the_lookups(gate, url, known):
    body = {**without("session_reference"), "agent": "nobody"}

    response = send(gate, url, body)

    assert response.status_code == 400
    assert response.json() == {"error": "invalid_field", "field": "session_reference"}
    assert_nothing_stored()


@pytest.mark.parametrize(
    "raw",
    [
        "{",
        "[]",
        '{"agent": "assistant", "arguments": {"ratio": NaN}}',
        '{"agent": "assistant", "arguments": {"ratio": 1e400}}',
    ],
)
def test_a_body_that_is_not_strict_json_is_refused(gate, url, known, raw):
    response = send(gate, url, raw)

    assert response.status_code == 400
    assert response.json() == {"error": "invalid_json"}
    assert_nothing_stored()


def test_another_media_type_is_refused(gate, url, known):
    response = gate.post(url, json.dumps(BODY), content_type="text/plain")

    assert response.status_code == 415
    assert response.json() == {"error": "unsupported_media_type"}
    assert_nothing_stored()


def test_a_get_is_not_allowed(gate, url, known):
    assert gate.get(url).status_code == 405
    assert_nothing_stored()


def test_an_audit_entry_that_cannot_be_written_cancels_the_arrival(
    url, known, monkeypatch
):
    def failing(self, *args, **kwargs):
        raise DatabaseError("audit entry refused")

    monkeypatch.setattr(AuditEntry, "save", failing)
    gate = Client(enforce_csrf_checks=True, raise_request_exception=False)

    response = send(gate, url, BODY)

    assert response.status_code == 500
    assert_nothing_stored()


@pytest.mark.django_db(transaction=True)
def test_a_real_http_request_stores_the_call(live_server, url, known):
    request = urllib.request.Request(
        live_server.url + url,
        data=json.dumps(BODY).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    with opener.open(request, timeout=10) as response:
        status = response.status
        answer = json.loads(response.read())

    call = Call.objects.get()
    assert status == 201
    assert answer == {"call": str(call.pk), "answer": "pending"}
    assert call.status == CallStatus.PENDING
