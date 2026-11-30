import json
import urllib.request
from datetime import timedelta
from types import SimpleNamespace

import pytest
from agents import agent_key, make_agent
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import DatabaseError
from django.urls import reverse
from gate_keys import GATE_HEADERS, gate_client
from requesters import make_requester

from reststroke.arrivals import DEFAULT_DEADLINE_SECONDS
from reststroke.decisions import decide
from reststroke.models import (
    AgentSession,
    AuditEntry,
    Call,
    Decision,
    DecisionRight,
    Tool,
)
from reststroke.statuses import CallStatus
from reststroke.utils import strict_json

pytestmark = pytest.mark.django_db

BODY = {
    "agent_key": agent_key("assistant"),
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
        "agent_key",
        "requester",
        "server",
        "tool",
        "session_reference",
        "origin_reference",
    )
}


@pytest.fixture
def url():
    return reverse("reststroke:arrival")


@pytest.fixture
def agent():
    return make_agent()


@pytest.fixture
def other_agent():
    return make_agent("other-agent")


@pytest.fixture
def requester(tool):
    return make_requester(tool)


@pytest.fixture
def tool():
    return Tool.objects.create(server="docs", name="search", arguments=OPEN)


@pytest.fixture
def decider(tool):
    group = Group.objects.create(name="deciders")
    DecisionRight.objects.create(tool=tool, group=group)
    user = get_user_model().objects.create_user("decider")
    user.groups.add(group)
    return user


@pytest.fixture
def known(agent, other_agent, requester, tool):
    return agent


def send(gate, url, body):
    return gate.post(url, body, content_type="application/json")


def without(key):
    return {name: value for name, value in BODY.items() if name != key}


def ask(gate, call_id):
    return gate.get(reverse("reststroke:answer", args=[call_id]))


def http_json(live_server, path, body=None):
    request = urllib.request.Request(
        live_server.url + path,
        data=None if body is None else json.dumps(body).encode(),
        headers=GATE_HEADERS
        if body is None
        else {**GATE_HEADERS, "Content-Type": "application/json"},
        method="GET" if body is None else "POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=10) as response:
        return response.status, json.loads(response.read())


def assert_stored_as_sent(call):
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
    assert call.deadline == call.created_at + timedelta(
        seconds=DEFAULT_DEADLINE_SECONDS
    )
    assert call.rights_class == Call.RightsClass.WITHIN
    assert len(call.fingerprint) == 64
    assert call.fingerprint == call.compute_fingerprint()


def assert_nothing_stored():
    assert not Call.objects.exists()
    assert not AgentSession.objects.exists()
    assert not AuditEntry.objects.exists()


def test_a_call_arrives_as_pending_with_all_its_fields(gate, url, known):
    response = send(gate, url, BODY)

    call = Call.objects.get()
    assert response.status_code == 201
    assert response["Content-Type"] == "application/json"
    assert response.json() == {
        "call": str(call.pk),
        "answer": "pending",
        "deadline": call.deadline.isoformat(),
    }
    assert_stored_as_sent(call)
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

    send(gate, url, {**BODY, "agent_key": agent_key("other-agent")})

    assert AgentSession.objects.count() == 2
    assert AgentSession.objects.get(agent=other_agent).reference == "session-1"


def test_two_identical_calls_are_two_calls(gate, url, known):
    first = send(gate, url, BODY).json()["call"]
    second = send(gate, url, BODY).json()["call"]

    assert first != second
    calls = Call.objects.all()
    assert [call.status for call in calls] == [CallStatus.PENDING] * 2
    assert AuditEntry.objects.count() == 2


NOBODY = [
    ("requester", "nobody", "unknown_requester"),
    ("tool", "missing", "unknown_tool"),
    ("server", "web", "unknown_tool"),
]
INVALID = (
    [("session_reference", None), ("origin_reference", None)]
    + [(key, "") for key in ("session_reference", "origin_reference")]
    + [
        (key, "x" * 256)
        for key in ("session_reference", "origin_reference", "server", "tool")
    ]
    + [
        ("arguments", [1]),
        ("justification", 5),
        ("requester", True),
    ]
)


@pytest.mark.parametrize(("key", "value", "code"), NOBODY)
def test_an_unknown_requester_or_tool_stores_nothing(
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


def test_a_reference_of_255_characters_is_accepted_and_stored(gate, url, known):
    session, origin = "s" * 255, "o" * 255

    response = send(
        gate, url, {**BODY, "session_reference": session, "origin_reference": origin}
    )

    assert response.status_code == 201
    call = Call.objects.get()
    assert call.session.reference == session
    assert call.origin_reference == origin


def test_the_keys_are_checked_before_the_lookups(gate, url, known):
    body = {**without("session_reference"), "agent_key": agent_key("nobody")}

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
    gate = gate_client(enforce_csrf_checks=True, raise_request_exception=False)

    response = send(gate, url, BODY)

    assert response.status_code == 500
    assert_nothing_stored()


@pytest.mark.django_db(transaction=True)
def test_a_real_http_request_stores_the_call(live_server, url, known):
    status, answer = http_json(live_server, url, BODY)

    call = Call.objects.get()
    assert status == 201
    assert answer == {
        "call": str(call.pk),
        "answer": "pending",
        "deadline": call.deadline.isoformat(),
    }
    assert call.status == CallStatus.PENDING


def test_a_person_accepts_and_the_gate_gets_yes(gate, url, known, decider):
    assert send(gate, url, BODY).json()["answer"] == "pending"
    call = Call.objects.get()
    assert_stored_as_sent(call)

    decide(
        call,
        decider,
        Decision.Outcome.ACCEPTED,
        reason="reason-7f3a",
        fingerprint=call.fingerprint,
    )
    response = ask(gate, call.pk)

    assert response.status_code == 200
    assert response["Content-Type"] == "application/json"
    assert response.json() == {"call": str(call.pk), "answer": "yes"}


@pytest.mark.parametrize("reason", ["reason-7f3a", ""])
def test_a_person_refuses_and_the_gate_gets_no_with_the_reason(
    gate, url, known, decider, reason
):
    send(gate, url, BODY)
    call = Call.objects.get()

    decide(
        call,
        decider,
        Decision.Outcome.REFUSED,
        reason=reason,
        fingerprint=call.fingerprint,
    )

    assert ask(gate, call.pk).json() == {
        "call": str(call.pk),
        "answer": "no",
        "reason": reason,
    }


def test_before_any_decision_the_answer_is_pending(gate, url, known):
    send(gate, url, BODY)
    call = Call.objects.get()

    for _ in range(2):
        response = ask(gate, call.pk)
        assert response.status_code == 200
        assert response.json() == {
            "call": str(call.pk),
            "answer": "pending",
            "deadline": call.deadline.isoformat(),
        }
        assert "no-store" in response["Cache-Control"]

    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert AuditEntry.objects.count() == 1
    assert not Decision.objects.exists()


def test_the_decision_on_one_call_leaves_the_identical_call_pending(
    gate, url, known, decider
):
    first = send(gate, url, BODY).json()["call"]
    second = send(gate, url, BODY).json()["call"]

    chosen = Call.objects.get(pk=first)
    decide(chosen, decider, Decision.Outcome.ACCEPTED, fingerprint=chosen.fingerprint)

    assert ask(gate, first).json()["answer"] == "yes"
    assert ask(gate, second).json()["answer"] == "pending"
    assert Call.objects.get(pk=second).status == CallStatus.PENDING


def test_with_no_the_gate_gets_the_reason_and_no_other_fact(gate, url, known, decider):
    send(gate, url, BODY)
    stored_call = Call.objects.get()
    decide(
        stored_call,
        decider,
        Decision.Outcome.REFUSED,
        reason="reason-7f3a",
        fingerprint=stored_call.fingerprint,
    )

    response = ask(gate, Call.objects.get().pk)

    assert response.json().keys() == {"call", "answer", "reason"}
    assert "decider" not in response.content.decode()


@pytest.mark.parametrize("identifier", ["next", "abc", "9" * 30])
def test_an_unknown_call_gets_unknown_call(gate, url, known, identifier):
    send(gate, url, BODY)
    if identifier == "next":
        identifier = str(Call.objects.get().pk + 1)

    response = ask(gate, identifier)

    assert response.status_code == 404
    assert response.json() == {"error": "unknown_call"}


def test_a_post_on_the_answer_is_not_allowed(gate, url, known):
    send(gate, url, BODY)
    call = Call.objects.get()

    response = gate_client().post(reverse("reststroke:answer", args=[call.pk]))

    assert response.status_code == 405
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING


@pytest.mark.django_db(transaction=True)
def test_a_real_http_request_gets_the_answer(live_server, url, known, decider):
    status, _ = http_json(live_server, url, BODY)
    call = Call.objects.get()
    assert status == 201

    decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)
    status, answer = http_json(live_server, f"{url}{call.pk}/")

    assert status == 200
    assert answer == {"call": str(call.pk), "answer": "yes"}


TYPED = {
    "query": {"type": "string"},
    "limit": {"type": "integer", "required": False},
}


@pytest.mark.parametrize(
    ("arguments", "code"),
    [
        ({"limit": 3}, "missing_argument"),
        ({"query": "x", "limit": "abc"}, "wrong_type"),
        ({"query": "x", "limit": True}, "wrong_type"),
        ({"query": "x", "other": 1}, "unexpected_argument"),
    ],
)
def test_a_malformed_call_is_refused_at_entry(gate, url, known, tool, arguments, code):
    Tool.objects.filter(pk=tool.pk).update(arguments=TYPED)

    response = send(gate, url, {**BODY, "arguments": arguments})

    call = Call.objects.get()
    expected = {"call": str(call.pk), "answer": "no", "reason": code}
    assert response.status_code == 201
    assert response.json() == expected
    assert ask(gate, call.pk).json() == expected
    assert call.status == CallStatus.REFUSED
    assert call.decisions.count() == 0
    entry = call.audit_entries.get()
    assert (entry.new_status, entry.reason_code, entry.rule) == (
        CallStatus.REFUSED,
        code,
        "",
    )


@pytest.mark.parametrize(
    "declaration",
    [
        ["query"],
        "query",
        {"query": "string"},
        {"query": {"type": ["string"]}},
        {"query": {"type": "date"}},
        {"query": {"type": "string", "max_length": "5"}},
        {"query": {"type": "string", "max_length": -1}},
        {"query": {"type": "string", "max_length": True}},
        {"query": {"type": "string", "allow_control": "false"}},
        {"query": {"type": "string", "allow_format": 1}},
        {"query": {"type": "string", "allow_bidi": "no"}},
    ],
)
def test_a_broken_declaration_refuses_the_call(gate, url, known, tool, declaration):
    Tool.objects.filter(pk=tool.pk).update(arguments=declaration)

    response = send(gate, url, {**BODY, "arguments": {"query": "x"}})

    call = Call.objects.get()
    expected = {"call": str(call.pk), "answer": "no", "reason": "unknown_type"}
    assert response.status_code == 201
    assert response.json() == expected
    assert call.status == CallStatus.REFUSED
    assert call.decisions.count() == 0
    assert call.audit_entries.get().reason_code == "unknown_type"


def test_a_call_that_matches_the_declaration_goes_on(gate, url, known, tool):
    Tool.objects.filter(pk=tool.pk).update(arguments=TYPED)

    response = send(gate, url, {**BODY, "arguments": {"query": "x"}})

    assert response.json()["answer"] == "pending"
    assert Call.objects.get().status == CallStatus.PENDING


RLO = chr(0x202E)
ZWJ = chr(0x200D)
LINE_SEPARATOR = chr(0x2028)
PARAGRAPH_SEPARATOR = chr(0x2029)
TEXTS = {"query": {"type": "string", "max_length": 5}}


@pytest.mark.parametrize(
    ("declaration", "text", "code"),
    [
        (TEXTS, "123456", "text_too_long"),
        (TEXTS, f"a{RLO}b", "character_not_allowed"),
        (TEXTS, "a\nb", "character_not_allowed"),
        (TEXTS, f"a{LINE_SEPARATOR}b", "character_not_allowed"),
        (TEXTS, f"a{PARAGRAPH_SEPARATOR}b", "character_not_allowed"),
        (TEXTS, f"a{ZWJ}b", "character_not_allowed"),
        (
            {"query": {"type": "string", "allow_control": True, "allow_format": True}},
            f"a{RLO}b",
            "character_not_allowed",
        ),
        (
            {"query": {"type": "string", "allow_bidi": True}},
            f"a{ZWJ}b",
            "character_not_allowed",
        ),
    ],
)
def test_a_text_that_breaks_its_declaration_is_refused(
    gate, url, known, tool, declaration, text, code
):
    Tool.objects.filter(pk=tool.pk).update(arguments=declaration)

    response = send(gate, url, {**BODY, "arguments": {"query": text}})

    call = Call.objects.get()
    assert response.json() == {"call": str(call.pk), "answer": "no", "reason": code}
    assert call.decisions.count() == 0
    assert call.audit_entries.get().reason_code == code


def test_a_text_that_the_declaration_allows_goes_on(gate, url, known, tool):
    declaration = {
        "query": {
            "type": "string",
            "allow_control": True,
            "allow_format": True,
            "allow_bidi": True,
        }
    }
    Tool.objects.filter(pk=tool.pk).update(arguments=declaration)
    text = f"a\nb{LINE_SEPARATOR}{ZWJ}{RLO}c" + "x" * 1000

    response = send(gate, url, {**BODY, "arguments": {"query": text}})

    assert response.json()["answer"] == "pending"


def nested(leaf, depth):
    for _ in range(depth):
        leaf = [leaf]
    return leaf


@pytest.mark.parametrize(
    ("arguments", "marked"),
    [
        ({"query": "a\x00b"}, {"query": "a␀b"}),
        ({"query": "a\ud800b"}, {"query": "a�b"}),
        ({"q\x00": 1}, {"q␀": 1}),
        (
            {"query": {"deep": ["x", {"k\udfff": "\x00"}]}},
            {"query": {"deep": ["x", {"k�": "␀"}]}},
        ),
        (
            {"query": {"a\x00": "hidden", "a␀": "shown", "a␀ (2)": "other"}},
            {"query": {"a␀ (3)": "hidden", "a␀": "shown", "a␀ (2)": "other"}},
        ),
        ({"query": nested("\x00", 90)}, {"query": nested("␀", 90)}),
    ],
)
def test_a_call_with_an_unstorable_character_is_refused_and_marked(
    gate, url, known, tool, arguments, marked
):
    declaration = {"query": {"type": "string", "allow_control": True}}
    Tool.objects.filter(pk=tool.pk).update(arguments=declaration)

    response = send(gate, url, {**BODY, "arguments": arguments})

    call = Call.objects.get()
    expected = {"call": str(call.pk), "answer": "no", "reason": "unstorable_character"}
    assert response.json() == expected
    assert ask(gate, call.pk).json() == expected
    assert call.audit_entries.get().reason_code == "unstorable_character"
    assert call.arguments == marked


def deep_body(depth):
    body = json.dumps({**BODY, "arguments": None})
    return body.replace("null", '{"query": ' + "[" * depth + "]" * depth + "}")


def test_arguments_nested_too_deep_are_refused_and_stored_with_none(gate, url, known):
    response = gate.post(url, deep_body(500), content_type="application/json")

    call = Call.objects.get()
    expected = {"call": str(call.pk), "answer": "no", "reason": "arguments_too_deep"}
    assert response.json() == expected
    assert call.status == CallStatus.REFUSED
    assert call.arguments == {}
    assert call.audit_entries.get().reason_code == "arguments_too_deep"


def test_a_body_that_the_parser_cannot_nest_is_invalid_json_and_stores_nothing(
    gate, url, known, monkeypatch
):
    def too_deep(*args, **kwargs):
        raise RecursionError

    monkeypatch.setattr(strict_json, "json", SimpleNamespace(loads=too_deep))

    response = gate.post(url, deep_body(5), content_type="application/json")

    assert response.status_code == 400
    assert response.json() == {"error": "invalid_json"}
    assert not Call.objects.exists()


def test_a_very_deep_body_never_fails_with_a_server_error(gate, url, known):
    response = gate.post(url, deep_body(100_000), content_type="application/json")

    if response.status_code == 400:
        assert response.json() == {"error": "invalid_json"}
        assert not Call.objects.exists()
    else:
        assert response.status_code == 201
        assert response.json()["reason"] == "arguments_too_deep"


def test_the_texts_of_the_requester_and_the_agent_are_stored_marked(gate, url, known):
    body = {
        **BODY,
        "requester_message": "a\x00b",
        "justification": "c\ud800d",
        "evidence": "e\udfffg\x00",
    }

    response = send(gate, url, body)

    call = Call.objects.get()
    assert response.json()["answer"] == "pending"
    assert call.requester_message == "a␀b"
    assert call.justification == "c�d"
    assert call.evidence == "e�g␀"
    assert call.fingerprint == call.compute_fingerprint()


@pytest.mark.parametrize(
    "key",
    [
        "requester",
        "server",
        "tool",
        "session_reference",
        "origin_reference",
    ],
)
@pytest.mark.parametrize("character", ["\x00", "\ud800"])
def test_a_reference_with_an_unstorable_character_is_an_error(
    gate, url, known, key, character
):
    response = send(gate, url, {**BODY, key: BODY[key] + character})

    assert response.status_code == 400
    assert response.json() == {"error": "invalid_character"}
    assert_nothing_stored()
