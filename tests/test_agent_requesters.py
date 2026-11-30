"""Each agent acts only for the requesters of its list (#152)."""

import asyncio

import pytest
from agents import agent_key, make_agent
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.urls import reverse
from gate_keys import GATE_KEY, gate_client
from requesters import make_requester
from tools import reviewed_tool

from reststroke.arrivals import REQUESTER_NOT_ALLOWED, receive_call
from reststroke.gate.client import ask_answer, send_call
from reststroke.gate.config import GateConfig
from reststroke.models import Agent, AuditEntry, Call, Decision, Rule
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db(transaction=True)

BODY = {
    "agent_key": agent_key("assistant"),
    "requester": "requester",
    "server": "docs",
    "tool": "search",
    "arguments": {"query": "x"},
    "session_reference": "session-1",
    "origin_reference": "origin-1",
}
NOT_ALLOWED = ("no", "not_allowed", "")
TARGET_DECLARATION = {"record": {"type": "string", "target": True}}


@pytest.fixture
def tools():
    """The tools ``search`` (open arguments) and ``read`` (a target argument)."""
    search = reviewed_tool(
        server="docs", name="search", sends_data_out=False, arguments=OPEN
    )
    reviewed_tool(
        server="docs", name="read", sends_data_out=False, arguments=TARGET_DECLARATION
    )
    Rule.objects.create(tool=search, effect=Rule.Effect.ACCEPT)
    return search


@pytest.fixture
def agent():
    return make_agent()


def arrive(client=None, **changes):
    client = gate_client() if client is None else client
    return client.post(
        reverse("reststroke:arrival"),
        {**BODY, **changes},
        content_type="application/json",
    )


def later(call_id):
    return gate_client().get(reverse("reststroke:answer", args=[call_id])).json()


def list_none(agent, requester):
    agent.requesters.clear()


def list_person(agent, requester):
    agent.requesters.set([requester])


def list_group(agent, requester):
    agent.requesters.clear()
    group = Group.objects.create(name="listed")
    requester.groups.add(group)
    agent.requester_groups.add(group)


@pytest.mark.parametrize("fill", [list_person, list_group])
def test_a_requester_in_the_list_goes_on_to_the_rules(tools, agent, fill):
    requester = make_requester(tools)
    fill(agent, requester)

    response = arrive()

    assert response.json()["answer"] == "yes"
    assert Call.objects.get().status == CallStatus.ACCEPTED


def list_other_person(agent, requester):
    agent.requesters.set([get_user_model().objects.create_user("other")])


def list_other_group(agent, requester):
    agent.requesters.clear()
    agent.requester_groups.add(Group.objects.create(name="other-group"))


@pytest.mark.parametrize(
    "fill", [list_none, list_other_person, list_other_group], ids=lambda f: f.__name__
)
def test_a_requester_outside_the_list_is_refused_before_any_rule(tools, agent, fill):
    requester = make_requester(tools)
    fill(agent, requester)

    response = arrive()

    call = Call.objects.get()
    expected = {"call": str(call.pk), "answer": "no", "reason": "not_allowed"}
    assert response.json() == expected
    assert later(call.pk) == expected
    assert call.status == CallStatus.REFUSED
    assert call.rights_class == ""
    assert not Decision.objects.exists()
    assert call.audit_entries.get().reason_code == REQUESTER_NOT_ALLOWED


def test_a_call_of_a_requester_outside_the_list_to_an_unknown_tool_is_stored(
    tools, agent
):
    make_requester(tools)
    agent.requesters.clear()

    arrive(tool="nope", arguments={"x": "y"})

    call = Call.objects.get()
    assert (call.tool, call.tool_name, call.server_name) == (None, "nope", "docs")
    assert call.status == CallStatus.REFUSED
    assert call.audit_entries.get().reason_code == REQUESTER_NOT_ALLOWED


def test_a_call_to_an_unknown_tool_of_a_requester_in_the_list_stays_an_error(
    tools, agent
):
    list_person(agent, make_requester(tools))

    response = arrive(tool="nope")

    assert response.status_code == 400
    assert response.json() == {"error": "unknown_tool"}
    assert not Call.objects.exists()


VARIANTS = {
    "plain": {},
    "unknown-tool": {"tool": "nope"},
    "bad-arguments": {"arguments": {"unexpected": 1}},
    "target": {"tool": "read", "arguments": {"record": "known"}},
    "daily-limit": {"limit": 0},
    "disabled-agent": {"disabled": True},
}


def seen_by_the_agent(url, **body):
    """Return what the gate hands to the agent, at arrival and a later ask."""
    config = GateConfig(reststroke_url=url, reststroke_key=GATE_KEY, time_limit=10.0)
    answer = asyncio.run(send_call(config, {**BODY, **body}))
    seen = [(answer.answer, answer.reason, answer.error)]
    if answer.call:
        later_answer = asyncio.run(ask_answer(config, answer.call))
        seen.append((later_answer.answer, later_answer.reason, later_answer.error))
    return seen


@pytest.mark.parametrize("variant", VARIANTS)
def test_the_agent_gets_one_answer_for_an_unknown_requester_and_one_outside_the_list(
    tools, agent, live_server, settings, variant
):
    options = dict(VARIANTS[variant])
    settings.RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT = options.pop("limit", 1000)
    if options.pop("disabled", False):
        agent.is_active = False
        agent.save()
    get_user_model().objects.create_user("outsider")
    get_user_model().objects.create_user("inactive-outsider", is_active=False)
    agent.requesters.set([get_user_model().objects.create_user("listed")])
    url = live_server.url + "/reststroke/"

    answers = {
        name: seen_by_the_agent(url, requester=name, **options)
        for name in ("ghost", "outsider", "inactive-outsider")
    }

    assert answers["ghost"] == [NOT_ALLOWED]
    assert answers["outsider"] == [NOT_ALLOWED, NOT_ALLOWED]
    assert answers["inactive-outsider"] == [NOT_ALLOWED, NOT_ALLOWED]
    calls = Call.objects.order_by("pk")
    assert [call.requester.get_username() for call in calls] == [
        "outsider",
        "inactive-outsider",
    ]
    assert {entry.reason_code for entry in AuditEntry.objects.all()} == {
        REQUESTER_NOT_ALLOWED
    }


def test_an_administrator_sets_and_unsets_the_list_in_the_admin(
    tools, agent, admin_client
):
    requester = make_requester(tools)
    agent.requesters.clear()
    group = Group.objects.create(name="listed")
    url = reverse("admin:reststroke_agent_change", args=[agent.pk])
    full = {
        "name": agent.name,
        "is_active": "on",
        "requesters": [requester.pk],
        "requester_groups": [group.pk],
    }

    assert arrive().json()["reason"] == "not_allowed"
    admin_client.post(url, full)
    assert list(Agent.objects.get().requesters.all()) == [requester]
    assert list(Agent.objects.get().requester_groups.all()) == [group]
    assert arrive(origin_reference="origin-2").json()["answer"] == "yes"
    admin_client.post(url, {"name": agent.name, "is_active": "on"})
    assert not Agent.objects.get().requesters.exists()
    assert not Agent.objects.get().requester_groups.exists()
    assert arrive(origin_reference="origin-3").json()["reason"] == "not_allowed"


def test_the_list_follows_the_groups_of_the_requester_at_each_arrival(tools, agent):
    requester = make_requester(tools)
    agent.requesters.clear()
    group = Group.objects.create(name="listed")
    agent.requester_groups.add(group)
    key = {"agent_key": BODY["agent_key"], "requester": "requester"}

    def call(origin):
        return receive_call(
            **key,
            server="docs",
            tool="search",
            session_reference="s",
            origin_reference=origin,
        ).status

    refused = call("o-1")
    requester.groups.add(group)
    accepted = call("o-2")
    requester.groups.remove(group)
    refused_again = call("o-3")

    assert (refused, accepted, refused_again) == (
        CallStatus.REFUSED,
        CallStatus.ACCEPTED,
        CallStatus.REFUSED,
    )
