"""The end date of the key of an agent stops its calls (#590)."""

import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from agents import agent_key, make_agent
from arrival_requests import (
    arrival_answer,
    arrived_call,
    get_answer,
    post_arrival,
    post_forward,
)
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from requesters import make_known
from tools import person, search_tool, staff, superuser

from reststroke.calls.decisions import decide
from reststroke.models import Agent, AgentToolRight, Call, Decision
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

PARIS = ZoneInfo("Europe/Paris")
END = date(2026, 6, 15)
ENDED = "agent_key_ended"


def paris(day, hour, minute=0, second=0):
    return datetime(2026, 6, day, hour, minute, second, tzinfo=PARIS)


@pytest.fixture
def clock(monkeypatch):
    """Return a function that sets the reading of the clock of the project."""

    def set_clock(moment):
        monkeypatch.setattr(timezone, "now", lambda: moment)

    set_clock(paris(10, 12))
    return set_clock


@pytest.fixture
def tool():
    tool = search_tool()
    make_known(tool)
    return tool


def refused_body(call, code=ENDED):
    return {"call": str(call.pk), "answer": "no", "reason": code}


def accept(call, tool):
    decide(
        call,
        person(f"decider-{call.pk}", tool),
        Decision.Outcome.ACCEPTED,
        fingerprint=call.fingerprint,
    )


def test_a_call_after_the_end_day_in_the_time_zone_is_stored_and_refused_at_entry(
    tool, clock
):
    Agent.objects.filter(name="assistant").update(key_end_date=END)
    clock(paris(16, 0))

    response = post_arrival()

    body = response.json()
    call = Call.objects.get(pk=body["call"])
    assert (response.status_code, body) == (201, refused_body(call))
    assert call.status == CallStatus.REFUSED
    assert call.decisions.count() == 0
    assert call.audit_entries.get().reason_code == ENDED
    assert get_answer(call.pk).json() == refused_body(call)


def test_the_arrival_takes_the_end_day_from_its_one_reading_of_the_clock(
    tool, monkeypatch
):
    Agent.objects.filter(name="assistant").update(key_end_date=END)
    last_second = paris(15, 23, 59, 59)
    after_midnight = paris(16, 0, 0, 1)
    readings = iter([last_second])
    monkeypatch.setattr(timezone, "now", lambda: next(readings, after_midnight))

    body = arrival_answer()

    assert body["answer"] == "pending"
    assert Call.objects.get().created_at == last_second


def test_an_end_date_that_a_person_moves_later_lets_a_new_call_pass(tool, clock):
    agent = Agent.objects.get()
    agent.key_end_date = END
    agent.save()
    clock(paris(16, 9))
    assert post_arrival(origin_reference="origin-a").json()["answer"] == "no"

    agent.key_end_date = date(2026, 6, 20)
    agent.save()

    assert post_arrival(origin_reference="origin-b").json()["answer"] == "pending"


def requester_outside_the_list(agent):
    Agent.requesters.through.objects.filter(agent=agent).delete()
    return "requester_not_allowed"


def disabled(agent):
    agent.is_active = False
    agent.save()
    return "agent_disabled"


@pytest.mark.parametrize("change", [requester_outside_the_list, disabled])
def test_a_key_that_ended_gives_way_to_the_list_and_to_a_disabled_agent(
    tool, clock, change
):
    agent = Agent.objects.get()
    agent.key_end_date = END
    agent.save()
    code = change(agent)
    clock(paris(16, 9))

    call = Call.objects.get(pk=arrival_answer()["call"])

    assert call.audit_entries.get().reason_code == code


def test_a_new_key_keeps_the_end_date_of_the_agent(tool, clock):
    agent = Agent.objects.get()
    agent.key_end_date = END
    agent.save()
    key = agent.make_key()

    assert Agent.objects.get().key_end_date == END
    assert (
        arrival_answer(agent_key=key, origin_reference="before")["answer"] == "pending"
    )
    clock(paris(16, 9))
    call = Call.objects.get(
        pk=arrival_answer(agent_key=key, origin_reference="after")["call"]
    )

    assert call.audit_entries.get().reason_code == ENDED


def open_calls_of_two_agents(tool, state):
    """Return a call of the agent and a call of another agent, in ``state``."""
    other = make_agent("other")
    AgentToolRight.objects.create(agent=other, tool=tool)
    calls = [
        arrived_call(agent_key=agent_key(name), origin_reference=f"origin-{name}")
        for name in ("assistant", "other")
    ]
    if state == "accepted":
        for call in calls:
            accept(call, tool)
    return calls


@pytest.mark.parametrize("state", ["pending", "accepted"])
def test_the_forward_refuses_the_open_call_of_an_agent_whose_key_ended(
    tool, clock, state
):
    call, other_call = open_calls_of_two_agents(tool, state)
    agent = Agent.objects.get(name="assistant")
    agent.key_end_date = date(2026, 6, 9)
    agent.save()

    if state == "pending":
        accept(call, tool)
        accept(other_call, tool)
    answer = post_forward(call.pk).json()
    other_answer = post_forward(other_call.pk).json()

    assert answer == refused_body(call)
    assert get_answer(call.pk).json() == refused_body(call)
    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED
    assert call.audit_entries.order_by("pk").last().reason_code == ENDED
    assert other_answer["answer"] == "yes"
    other_call.refresh_from_db()
    assert other_call.status == CallStatus.FORWARDED


@pytest.mark.parametrize(
    ("moment", "answer"),
    [(paris(15, 23, 59, 59), "yes"), (paris(16, 0), "no")],
    ids=["on-the-end-day", "the-day-after"],
)
def test_a_call_accepted_on_the_end_day_is_forwarded_that_day_and_refused_the_next(
    tool, clock, moment, answer
):
    Agent.objects.filter(name="assistant").update(key_end_date=END)
    clock(paris(15, 12))
    call = arrived_call()
    accept(call, tool)
    clock(moment)

    assert post_forward(call.pk).json()["answer"] == answer


def leave_the_list(call, tool):
    Agent.requesters.through.objects.filter(agent=call.agent).delete()
    return "requester_left_list"


def remove_the_tool(call, tool):
    tool.delete()
    return ENDED


@pytest.mark.parametrize("change", [leave_the_list, remove_the_tool])
def test_at_the_forward_the_list_comes_before_the_end_date_and_the_end_date_before_the_tool(
    tool, clock, change
):
    call = arrived_call()
    accept(call, tool)
    Agent.objects.filter(name="assistant").update(key_end_date=END)
    code = change(call, tool)
    clock(paris(16, 0))

    post_forward(call.pk)

    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED
    assert call.audit_entries.order_by("pk").last().reason_code == code


def admin_client():
    client = Client()
    client.force_login(superuser("admin"))
    return client


@pytest.mark.parametrize("codename", ["change_agent", "view_agent"])
def test_the_help_text_of_the_end_date_names_the_time_zone_of_the_project(
    settings, codename
):
    settings.TIME_ZONE = "Asia/Tokyo"
    agent = make_agent()
    client = Client()
    client.force_login(staff("reader", codenames=(codename,)))

    page = client.get(
        reverse("admin:reststroke_agent_change", args=[agent.pk])
    ).content.decode()

    row = re.search(
        r'class="form-row field-key_end_date".*?(?=class="form-row|</fieldset>)',
        page,
        re.DOTALL,
    )
    assert row is not None
    assert "Asia/Tokyo" in row.group(0)


def test_a_person_sets_and_clears_the_end_date_on_the_page_of_an_agent():
    agent = make_agent()
    client = admin_client()
    url = reverse("admin:reststroke_agent_change", args=[agent.pk])
    form = {"name": agent.name, "is_active": "on"}

    for value in ("2026-06-15", ""):
        response = client.post(url, {**form, "key_end_date": value})
        assert response.status_code == 302
        agent.refresh_from_db()
        state = (agent.key_end_date, agent.is_active, agent.name)

        assert state == (END if value else None, True, "assistant")
