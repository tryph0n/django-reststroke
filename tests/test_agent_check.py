import json
import logging
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from agents import agent_key, make_agent
from arrival_requests import arrived_call
from declarations import OPEN
from django.urls import reverse
from django.utils import timezone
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


def test_the_key_of_a_disabled_agent_gets_no_with_the_reason_and_stores_nothing(
    gate, url
):
    store_rows(is_active=False)
    counts = stored_counts()

    response = check(gate, url, {"agent_key": KEY})

    assert response.status_code == 200
    assert response.json() == {"answer": "no", "reason": "agent_disabled"}
    assert stored_counts() == counts


ON_THE_END_DAY = date(2026, 6, 15)


@pytest.fixture
def clock(monkeypatch):
    """Return a function that sets the reading of the clock of the project."""

    def set_clock(moment):
        monkeypatch.setattr(timezone, "now", lambda: moment)

    return set_clock


def paris(day, hour, minute=0):
    return datetime(2026, 6, day, hour, minute, tzinfo=ZoneInfo("Europe/Paris"))


@pytest.mark.parametrize(
    ("moment", "is_active", "answer"),
    [
        (paris(15, 23, 59), True, {"answer": "yes"}),
        (paris(16, 0, 0), True, {"answer": "no", "reason": "agent_key_ended"}),
        (paris(16, 0, 0), False, {"answer": "no", "reason": "agent_disabled"}),
    ],
    ids=["on the end day", "the day after", "disabled and ended"],
)
def test_the_end_date_of_the_key_is_read_on_the_day_of_the_check(
    gate, url, clock, moment, is_active, answer
):
    store_rows()
    Agent.objects.update(key_end_date=ON_THE_END_DAY, is_active=is_active)
    clock(moment)
    counts = stored_counts()

    response = check(gate, url, {"agent_key": KEY})

    assert response.status_code == 200
    assert response.json() == answer
    assert stored_counts() == counts


def test_an_ended_key_writes_one_warning_that_names_the_agent_and_not_the_key(
    gate, url, clock, caplog
):
    make_agent(key_end_date=ON_THE_END_DAY)
    clock(paris(16, 9))

    with caplog.at_level(logging.DEBUG):
        check(gate, url, {"agent_key": KEY})

    ours = [r for r in caplog.records if r.name.startswith("reststroke")]
    assert [record.levelno for record in ours] == [logging.WARNING]
    assert "'assistant' has ended" in caplog.text
    assert KEY not in caplog.text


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
    ("key", "active", "expected"),
    [
        ("key-of-nobody", True, "no agent has the key"),
        (KEY, False, "'assistant' is disabled"),
    ],
)
def test_a_refused_key_writes_one_warning_that_never_holds_the_key(
    gate, url, caplog, key, active, expected
):
    make_agent(is_active=active)

    with caplog.at_level(logging.DEBUG):
        check(gate, url, {"agent_key": key})

    ours = [r for r in caplog.records if r.name.startswith("reststroke")]
    assert [record.levelno for record in ours] == [logging.WARNING]
    assert expected in caplog.text
    assert key not in caplog.text


def test_an_active_key_writes_no_log_line(gate, url, caplog):
    make_agent()

    with caplog.at_level(logging.DEBUG):
        check(gate, url, {"agent_key": KEY})

    assert [r for r in caplog.records if r.name.startswith("reststroke")] == []
