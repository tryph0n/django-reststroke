import json
import logging
from datetime import date

import pytest
from agents import agent_key, make_agent
from arrival_requests import arrived_call
from clocks import paris
from declarations import OPEN
from django.urls import reverse
from gate_helpers import logged_fields
from requesters import make_requester

from reststroke.models import Agent, AgentSession, AuditEntry, Call, Tool

pytestmark = pytest.mark.django_db

KEY = agent_key("assistant")


@pytest.fixture
def url():
    return reverse("reststroke:agent_check")


def check(gate, url, body):
    return gate.post(url, body, content_type="application/json")


def store_rows(is_active=True):
    """Store a call, a session and an audit entry, then set the agent flag."""
    tool = Tool.objects.create(server="docs", name="search", arguments=OPEN)
    make_requester(tool)
    agent = make_agent()
    arrived_call()
    agent.is_active = is_active
    agent.save()
    assert Call.objects.exists()
    assert AgentSession.objects.exists()
    assert AuditEntry.objects.exists()


def stored_counts():
    return (
        Call.objects.count(),
        AgentSession.objects.count(),
        AuditEntry.objects.count(),
    )


def test_the_key_of_an_active_agent_gets_yes_and_stores_nothing(gate, url):
    store_rows()
    counts = stored_counts()

    response = check(gate, url, {"agent_key": KEY})

    assert response.status_code == 200
    assert response.json() == {"answer": "yes"}
    assert stored_counts() == counts


def test_the_key_of_a_disabled_agent_gets_no_with_the_reason_also_when_it_ended(
    gate, url
):
    store_rows(is_active=False)
    Agent.objects.update(key_end_date=date(2000, 1, 1))
    counts = stored_counts()

    response = check(gate, url, {"agent_key": KEY})

    assert response.status_code == 200
    assert response.json() == {"answer": "no", "reason": "agent_disabled"}
    assert stored_counts() == counts


ON_THE_END_DAY = date(2026, 6, 15)


@pytest.mark.parametrize(
    ("moment", "answer"),
    [
        (paris(15, 23, 59), {"answer": "yes"}),
        (paris(16, 0, 0), {"answer": "no", "reason": "agent_key_ended"}),
    ],
    ids=["on the end day", "the day after"],
)
def test_the_end_date_of_the_key_is_read_on_the_day_of_the_check(
    gate, url, clock, moment, answer
):
    store_rows()
    Agent.objects.update(key_end_date=ON_THE_END_DAY)
    clock(moment)
    counts = stored_counts()

    response = check(gate, url, {"agent_key": KEY})

    assert response.status_code == 200
    assert response.json() == answer
    assert stored_counts() == counts


REFUSED = [
    pytest.param({}, 422, {"error": "invalid_field", "field": "agent_key"}, id="none"),
    pytest.param(
        {"agent_key": ""},
        422,
        {"error": "invalid_field", "field": "agent_key"},
        id="empty",
    ),
    pytest.param(
        {"agent_key": 7},
        422,
        {"error": "invalid_field", "field": "agent_key"},
        id="number",
    ),
    pytest.param(
        {"agent_key": "key-of-nobody"},
        403,
        {"error": "unknown_agent"},
        id="no-agent",
    ),
    pytest.param(
        {"agent_key": "key-of-assistant\x00"},
        403,
        {"error": "unknown_agent"},
        id="nul",
    ),
    pytest.param(
        {"agent_key": "key-of-assistant\ud800"},
        403,
        {"error": "unknown_agent"},
        id="surrogate",
    ),
]


@pytest.mark.parametrize(("body", "status", "answer"), REFUSED)
def test_a_refused_request_gets_its_code_and_stores_nothing(
    gate, url, body, status, answer
):
    tool = Tool.objects.create(server="docs", name="search", arguments=OPEN)
    make_requester(tool)
    make_agent()
    arrived_call()
    counts = (Call.objects.count(), AgentSession.objects.count())
    entries = AuditEntry.objects.count()

    response = check(gate, url, body)

    assert (response.status_code, response.json()) == (status, answer)
    assert (Call.objects.count(), AgentSession.objects.count()) == counts
    assert AuditEntry.objects.count() == entries


@pytest.mark.parametrize(
    ("raw", "content_type", "status", "answer"),
    [
        ("{", "application/json", 400, {"error": "invalid_json"}),
        ("[]", "application/json", 400, {"error": "invalid_json"}),
        ('{"agent_key": NaN}', "application/json", 400, {"error": "invalid_json"}),
        (
            json.dumps({"agent_key": KEY}),
            "text/plain",
            415,
            {"error": "unsupported_media_type"},
        ),
    ],
)
def test_a_body_that_is_not_json_or_a_media_type_is_refused(
    gate, url, raw, content_type, status, answer
):
    make_agent()

    response = gate.post(url, raw, content_type=content_type)

    assert (response.status_code, response.json()) == (status, answer)
    assert not Call.objects.exists()
    assert not AuditEntry.objects.exists()


def test_a_get_gets_405(gate, url):
    assert gate.get(url).status_code == 405


@pytest.mark.parametrize(
    ("key", "agent_fields", "expected", "event", "agent"),
    [
        ("key-of-nobody", {}, "no agent has the key", "agent_check_no_agent", None),
        (
            KEY,
            {"is_active": False},
            "'assistant' is disabled",
            "agent_check_disabled",
            "assistant",
        ),
        (
            KEY,
            {"key_end_date": date(2000, 1, 1)},
            "'assistant' has ended",
            "agent_check_key_ended",
            "assistant",
        ),
    ],
)
def test_a_refused_key_writes_one_warning_with_its_event_that_never_holds_the_key(
    gate, url, caplog, key, agent_fields, expected, event, agent
):
    make_agent(**agent_fields)

    with caplog.at_level(logging.DEBUG):
        check(gate, url, {"agent_key": key})

    ours = [r for r in caplog.records if r.name.startswith("reststroke")]
    assert [record.levelno for record in ours] == [logging.WARNING]
    assert expected in caplog.text
    assert key not in caplog.text
    assert logged_fields(caplog, event) == [
        {"reststroke_event": event, **({"reststroke_agent": agent} if agent else {})}
    ]


def test_an_active_key_writes_no_log_line(gate, url, caplog):
    make_agent()

    with caplog.at_level(logging.DEBUG):
        check(gate, url, {"agent_key": KEY})

    assert [r for r in caplog.records if r.name.startswith("reststroke")] == []
