import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from agents import agent_key, make_agent
from arrival_requests import arrival_body, get_answer, post_body
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.urls import reverse
from requesters import make_requester
from tools import person

from reststroke.calls.arrivals import DEFAULT_DEADLINE_SECONDS
from reststroke.calls.decisions import decide
from reststroke.models import (
    AgentSession,
    AuditEntry,
    Call,
    Decision,
    Tool,
)
from reststroke.statuses import CallStatus
from reststroke.utils import strict_json

pytestmark = pytest.mark.django_db

FULL_BODY = arrival_body(
    arguments={
        "query": "été",
        "limit": 10,
        "ratio": 1.5,
        "big": 1e16,
        "filters": {"tags": ["a", "b"], "exact": True, "after": None},
    },
    requester_message="text-message-7f3a",
    justification="text-justification-7f3a",
    evidence="text-evidence-7f3a",
)
REQUIRED = {
    key: FULL_BODY[key]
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
    return person("decider", tool)


@pytest.fixture
def known(agent, other_agent, requester, tool):
    return agent


def without(key):
    return {name: value for name, value in FULL_BODY.items() if name != key}


def assert_stored_as_sent(call):
    assert call.agent.name == "assistant"
    assert call.requester.get_username() == "requester"
    assert call.tool == Tool.objects.get(server="docs", name="search")
    assert call.tool_name == "search"
    assert call.server_name == "docs"
    assert call.arguments == json.loads(json.dumps(FULL_BODY["arguments"]))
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


def test_a_call_arrives_as_pending_with_all_its_fields(gate, known):
    response = post_body(FULL_BODY, gate)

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


def test_only_the_required_keys_are_enough(gate, known):
    response = post_body(REQUIRED, gate)

    call = Call.objects.get()
    assert response.status_code == 201
    assert call.arguments == {}
    assert call.requester_message == ""
    assert call.justification == ""
    assert call.evidence == ""


def test_an_unknown_key_is_ignored(gate, known):
    response = post_body({**FULL_BODY, "unknown-key": "value"}, gate)

    assert response.status_code == 201
    assert response.json()["answer"] == "pending"


def test_the_same_agent_and_session_reference_give_one_session(
    gate, known, other_agent
):
    post_body(FULL_BODY, gate)
    post_body(FULL_BODY, gate)

    session = AgentSession.objects.get()
    assert list(Call.objects.values_list("session", flat=True)) == [session.pk] * 2

    post_body({**FULL_BODY, "agent_key": agent_key("other-agent")}, gate)

    assert AgentSession.objects.count() == 2
    assert AgentSession.objects.get(agent=other_agent).reference == "session-1"


def test_two_identical_calls_are_two_calls(gate, known):
    first = post_body(FULL_BODY, gate).json()["call"]
    second = post_body(FULL_BODY, gate).json()["call"]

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
    + [("session_reference", "")]
    + [
        (key, "x" * 256)
        for key in ("session_reference", "origin_reference", "server", "tool")
    ]
    + [
        ("arguments", [1]),
    ]
)


@pytest.mark.parametrize(("key", "value", "code"), NOBODY)
def test_an_unknown_requester_or_tool_stores_nothing(gate, known, key, value, code):
    response = post_body({**FULL_BODY, key: value}, gate)

    assert response.status_code == 422
    assert response.json() == {"error": code}
    assert_nothing_stored()


def test_a_requester_found_under_another_spelling_stores_nothing(
    gate, known, monkeypatch
):
    manager = type(get_user_model()._default_manager)
    monkeypatch.setattr(
        manager,
        "get_by_natural_key",
        lambda self, name: self.get(**{f"{self.model.USERNAME_FIELD}__iexact": name}),
    )

    response = post_body({**FULL_BODY, "requester": "REQUESTER"}, gate)

    assert response.status_code == 422
    assert response.json() == {"error": "unknown_requester"}
    assert_nothing_stored()


@pytest.mark.parametrize(("key", "value"), INVALID)
def test_an_invalid_field_stores_nothing(gate, known, key, value):
    body = without(key) if value is None else {**FULL_BODY, key: value}

    response = post_body(body, gate)

    assert response.status_code == 422
    assert response.json() == {"error": "invalid_field", "field": key}
    assert_nothing_stored()


def test_a_reference_of_255_characters_is_accepted_and_stored(gate, known):
    session, origin = "s" * 255, "o" * 255

    response = post_body(
        {**FULL_BODY, "session_reference": session, "origin_reference": origin}, gate
    )
    assert response.status_code == 201
    call = Call.objects.get()
    assert call.session.reference == session
    assert call.origin_reference == origin


def test_the_keys_are_checked_before_the_lookups(gate, known):
    body = {**without("session_reference"), "agent_key": agent_key("nobody")}

    response = post_body(body, gate)

    assert response.status_code == 422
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
def test_a_body_that_is_not_strict_json_is_refused(gate, known, raw):
    response = post_body(raw, gate)

    assert response.status_code == 400
    assert response.json() == {"error": "invalid_json"}
    assert_nothing_stored()


def test_another_media_type_is_refused(gate, url, known):
    response = gate.post(url, json.dumps(FULL_BODY), content_type="text/plain")

    assert response.status_code == 415
    assert response.json() == {"error": "unsupported_media_type"}
    assert_nothing_stored()


def test_a_person_accepts_and_the_gate_gets_yes(gate, known, decider):
    assert post_body(FULL_BODY, gate).json()["answer"] == "pending"
    call = Call.objects.get()
    assert_stored_as_sent(call)

    decide(
        call,
        decider,
        Decision.Outcome.ACCEPTED,
        reason="reason-7f3a",
        fingerprint=call.fingerprint,
    )
    response = get_answer(call.pk, gate)

    assert response.status_code == 200
    assert response["Content-Type"] == "application/json"
    assert response.json() == {
        "call": str(call.pk),
        "answer": "yes",
        "server": "docs",
        "tool": "search",
        "arguments": json.loads(json.dumps(FULL_BODY["arguments"])),
        "requester": "requester",
    }


@pytest.mark.parametrize("reason", ["reason-7f3a"])
def test_a_person_refuses_and_the_gate_gets_no_with_the_reason(
    gate, known, decider, reason
):
    post_body(FULL_BODY, gate)
    call = Call.objects.get()

    decide(
        call,
        decider,
        Decision.Outcome.REFUSED,
        reason=reason,
        fingerprint=call.fingerprint,
    )

    assert get_answer(call.pk, gate).json() == {
        "call": str(call.pk),
        "answer": "no",
        "reason": reason,
    }


def test_before_any_decision_the_answer_is_pending(gate, known):
    post_body(FULL_BODY, gate)
    call = Call.objects.get()

    for _ in range(2):
        response = get_answer(call.pk, gate)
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
    gate, known, decider
):
    first = post_body(FULL_BODY, gate).json()["call"]
    second = post_body(FULL_BODY, gate).json()["call"]

    chosen = Call.objects.get(pk=first)
    decide(chosen, decider, Decision.Outcome.ACCEPTED, fingerprint=chosen.fingerprint)

    assert get_answer(first, gate).json()["answer"] == "yes"
    assert get_answer(second, gate).json()["answer"] == "pending"
    assert Call.objects.get(pk=second).status == CallStatus.PENDING


@pytest.mark.parametrize("identifier", ["next", "abc"])
def test_an_unknown_call_gets_unknown_call(gate, known, identifier):
    post_body(FULL_BODY, gate)
    if identifier == "next":
        identifier = str(Call.objects.get().pk + 1)

    response = get_answer(identifier, gate)

    assert response.status_code == 404
    assert response.json() == {"error": "unknown_call"}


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
def test_a_malformed_call_is_refused_at_entry(gate, known, tool, arguments, code):
    Tool.objects.filter(pk=tool.pk).update(arguments=TYPED)

    response = post_body({**FULL_BODY, "arguments": arguments}, gate)

    call = Call.objects.get()
    expected = {"call": str(call.pk), "answer": "no", "reason": code}
    assert response.status_code == 201
    assert response.json() == expected
    assert get_answer(call.pk, gate).json() == expected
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
        {"query": "string"},
        {"query": {"type": ["string"]}},
        {"query": {"type": "date"}},
        {"query": {"type": "string", "max_length": "5"}},
        {"query": {"type": "string", "max_length": -1}},
        {"query": {"type": "string", "max_length": True}},
        {"query": {"type": "string", "allow_control": "false"}},
    ],
)
def test_a_broken_declaration_refuses_the_call(gate, known, tool, declaration):
    Tool.objects.filter(pk=tool.pk).update(arguments=declaration)

    response = post_body({**FULL_BODY, "arguments": {"query": "x"}}, gate)

    call = Call.objects.get()
    expected = {"call": str(call.pk), "answer": "no", "reason": "unknown_type"}
    assert response.status_code == 201
    assert response.json() == expected
    assert call.status == CallStatus.REFUSED
    assert call.decisions.count() == 0
    assert call.audit_entries.get().reason_code == "unknown_type"


def test_a_call_that_matches_the_declaration_goes_on(gate, known, tool):
    Tool.objects.filter(pk=tool.pk).update(arguments=TYPED)

    response = post_body({**FULL_BODY, "arguments": {"query": "x"}}, gate)

    assert response.json()["answer"] == "pending"
    assert Call.objects.get().status == CallStatus.PENDING


RLO = chr(0x202E)
ZWJ = chr(0x200D)
LINE_SEPARATOR = chr(0x2028)
TEXTS = {"query": {"type": "string", "max_length": 5}}


@pytest.mark.parametrize(
    ("declaration", "text", "code"),
    [
        (TEXTS, "123456", "text_too_long"),
        (TEXTS, f"a{RLO}b", "character_not_allowed"),
        (TEXTS, "a\nb", "character_not_allowed"),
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
    gate, known, tool, declaration, text, code
):
    Tool.objects.filter(pk=tool.pk).update(arguments=declaration)

    response = post_body({**FULL_BODY, "arguments": {"query": text}}, gate)

    call = Call.objects.get()
    assert response.json() == {"call": str(call.pk), "answer": "no", "reason": code}
    assert call.decisions.count() == 0
    assert call.audit_entries.get().reason_code == code


def test_a_text_that_the_declaration_allows_goes_on(gate, known, tool):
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

    response = post_body({**FULL_BODY, "arguments": {"query": text}}, gate)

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
    gate, known, tool, arguments, marked
):
    declaration = {"query": {"type": "string", "allow_control": True}}
    Tool.objects.filter(pk=tool.pk).update(arguments=declaration)

    response = post_body({**FULL_BODY, "arguments": arguments}, gate)

    call = Call.objects.get()
    expected = {"call": str(call.pk), "answer": "no", "reason": "unstorable_character"}
    assert response.json() == expected
    assert get_answer(call.pk, gate).json() == expected
    assert call.audit_entries.get().reason_code == "unstorable_character"
    assert call.arguments == marked


def deep_body(depth):
    body = json.dumps({**FULL_BODY, "arguments": None})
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


def test_the_texts_of_the_requester_and_the_agent_are_stored_marked(gate, known):
    body = {
        **FULL_BODY,
        "requester_message": "a\x00b",
        "justification": "c\ud800d",
        "evidence": "e\udfffg\x00",
    }

    response = post_body(body, gate)

    call = Call.objects.get()
    assert response.json()["answer"] == "pending"
    assert call.requester_message == "a␀b"
    assert call.justification == "c�d"
    assert call.evidence == "e�g␀"
    assert call.fingerprint == call.compute_fingerprint()


@pytest.mark.parametrize(
    ("key", "character"),
    [
        ("requester", "\x00"),
        ("server", "\x00"),
        ("tool", "\x00"),
        ("session_reference", "\x00"),
        ("origin_reference", "\x00"),
        ("origin_reference", "\ud800"),
    ],
)
def test_a_reference_with_an_unstorable_character_is_an_error(
    gate, known, key, character
):
    response = post_body({**FULL_BODY, key: FULL_BODY[key] + character}, gate)

    assert response.status_code == 422
    assert response.json() == {"error": "invalid_character"}
    assert_nothing_stored()
