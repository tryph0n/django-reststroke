"""Only a party with the key of a known gate reaches the routes of reststroke (#189)."""

import json

import pytest
from agents import agent_key, make_agent
from declarations import OPEN
from django.test import Client
from django.urls import reverse
from gate_keys import GATE_KEY, gate_client
from requesters import make_requester
from rules import rule_in_force
from tools import reviewed_tool

from reststroke.models import (
    AgentSession,
    AuditEntry,
    Call,
    Decision,
    Rule,
    Tool,
)
from reststroke.urls import urlpatterns
from reststroke.utils.keys import key_hash

pytestmark = pytest.mark.django_db

ARRIVAL = {
    "agent_key": agent_key("assistant"),
    "requester": "requester",
    "server": "docs",
    "tool": "search",
    "session_reference": "session-1",
}
# What a party may send: a call that reststroke would accept, a call for a user
# name that does not exist, the bodies of the forward and of a report, a new
# definition of the tool (#187), a tool report and a notice that would make a
# known gate forget the definitions of the server (#291), no JSON.
BODIES = [
    (json.dumps({**ARRIVAL, "origin_reference": "origin-3"}), "application/json"),
    (
        json.dumps({**ARRIVAL, "requester": "nobody", "origin_reference": "origin-4"}),
        "application/json",
    ),
    (json.dumps({}), "application/json"),
    (json.dumps({"outcome": "failed"}), "application/json"),
    (
        json.dumps({"server": "docs", "tools": [{"name": "search", "title": "x"}]}),
        "application/json",
    ),
    (
        json.dumps({"server": "docs", "tools": [{"name": "search", "title": "\x00"}]}),
        "application/json",
    ),
    (json.dumps({"server": "docs", "code": "status_400"}), "application/json"),
    ("not json", "text/plain"),
]
REFUSAL = (401, b'{"error": "unknown_gate"}', 'Bearer realm="reststroke"')


def answer_of(response):
    return (
        response.status_code,
        response.content,
        response.headers.get("WWW-Authenticate"),
    )


def state():
    return (
        list(Call.objects.order_by("pk").values_list("pk", "status", "outcome")),
        list(AuditEntry.objects.order_by("pk").values_list("pk", flat=True)),
        list(Decision.objects.order_by("pk").values_list("pk", flat=True)),
        list(AgentSession.objects.order_by("pk").values_list("pk", flat=True)),
        list(
            Tool.objects.order_by("pk").values_list(
                "pk", "definition", "reviewed_fingerprint"
            )
        ),
    )


@pytest.fixture
def call_ids():
    """An accepted call, a forwarded call with no outcome, and an unknown call."""
    tool = reviewed_tool(
        server="docs", name="search", sends_data_out=False, arguments=OPEN
    )
    make_agent()
    make_requester(tool)
    rule_in_force(tool, Rule.Effect.ACCEPT)
    gate = gate_client()
    accepted, forwarded = (
        gate.post(
            reverse("reststroke:arrival"),
            {**ARRIVAL, "origin_reference": origin},
            content_type="application/json",
        ).json()["call"]
        for origin in ("origin-1", "origin-2")
    )
    forward = gate.post(
        reverse("reststroke:forward", args=[forwarded]),
        {},
        content_type="application/json",
    )
    assert forward.json()["answer"] == "yes"
    return [accepted, forwarded, "0"]


AUTHORIZATIONS = {
    "none": None,
    "unknown-key": "Bearer not-a-known-key",
    "other-scheme": f"Basic {GATE_KEY}",
    "hash-as-key": f"Bearer {key_hash(GATE_KEY)}",
    "empty-key": "Bearer ",
}
UNKNOWN_PARTIES = [
    pytest.param(pattern, authorization, id=f"{name}-{pattern.name}")
    for name, authorization in AUTHORIZATIONS.items()
    for pattern in urlpatterns
    if name == "none" or pattern.name == "arrival"
]


@pytest.mark.parametrize(("pattern", "authorization"), UNKNOWN_PARTIES)
def test_a_party_without_a_known_key_gets_one_refusal_and_changes_nothing(
    call_ids, pattern, authorization
):
    party = Client(
        headers={} if authorization is None else {"Authorization": authorization},
        enforce_csrf_checks=True,
    )
    before = state()
    names = pattern.pattern.converters
    urls = [
        reverse(f"reststroke:{pattern.name}", kwargs=dict.fromkeys(names, call_id))
        for call_id in (call_ids if names else [None])
    ]

    answers = {answer_of(party.get(url)) for url in urls} | {
        answer_of(party.post(url, body, content_type=content_type))
        for url in urls
        for body, content_type in BODIES
    }

    assert answers == {REFUSAL}
    assert state() == before


@pytest.mark.parametrize(
    ("known", "authorization", "status"),
    [
        (["first-key", "second-key"], "Bearer second-key", 404),
        (None, "Bearer first-key", 401),
        (["first-key"], "bearer first-key", 404),
    ],
    ids=["second-of-two", "unset", "lowercase-scheme"],
)
def test_a_gate_is_known_while_the_hash_of_its_key_is_in_the_settings(
    settings, known, authorization, status
):
    if known is None:
        del settings.RESTSTROKE_GATE_KEY_HASHES
    else:
        settings.RESTSTROKE_GATE_KEY_HASHES = [key_hash(key) for key in known]
    party = Client(headers={"Authorization": authorization})

    response = party.get(reverse("reststroke:answer", args=["0"]))

    assert response.status_code == status


@pytest.mark.parametrize(
    ("setting", "status"),
    [
        (None, 401),
        (["é"], 401),
        ([None], 401),
        (["é", key_hash(GATE_KEY)], 404),
    ],
    ids=["none", "non-ascii", "none-item", "bad-then-good"],
)
def test_a_wrong_type_in_the_settings_never_raises_and_means_no_known_gate(
    settings, setting, status
):
    settings.RESTSTROKE_GATE_KEY_HASHES = setting
    party = Client(headers={"Authorization": f"Bearer {GATE_KEY}"})

    response = party.get(reverse("reststroke:answer", args=["0"]))

    assert response.status_code == status
