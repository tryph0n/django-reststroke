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
from rules import rule_in_force
from tools import reviewed_tool

from reststroke.agent_lists import one_change
from reststroke.calls.arrivals import REQUESTER_NOT_ALLOWED, receive_call
from reststroke.calls.decisions import DecisionRefused, decide
from reststroke.gate.client import ask_answer, send_call
from reststroke.gate.config import GateConfig
from reststroke.models import Agent, Call, Decision, DecisionRight, Rule
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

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
    rule_in_force(search, Rule.Effect.ACCEPT)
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


def test_a_requester_in_the_list_goes_on_to_the_rules(tools, agent):
    list_person(agent, make_requester(tools))

    response = arrive()

    assert response.json()["answer"] == "yes"
    assert Call.objects.get().status == CallStatus.ACCEPTED


def list_other_person(agent, requester):
    agent.requesters.set([get_user_model().objects.create_user("other")])


@pytest.mark.parametrize(
    "fill", [list_none, list_other_person], ids=lambda f: f.__name__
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


def test_a_name_longer_than_a_column_is_the_same_error_for_each_requester(tools, agent):
    make_requester(tools)
    agent.requesters.clear()

    responses = [arrive(requester=name, tool="t" * 256) for name in ("requester", "x")]

    assert [(r.status_code, r.json()) for r in responses] == [
        (400, {"error": "invalid_field", "field": "tool"})
    ] * 2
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
    assert [
        [entry.reason_code for entry in call.audit_entries.all()] for call in calls
    ] == [[REQUESTER_NOT_ALLOWED]] * 2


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


def forward(call_id):
    return gate_client().post(
        reverse("reststroke:forward", args=[call_id]),
        {},
        content_type="application/json",
    )


def leave_the_list_as_person(agent, requester, listed, admin_client):
    agent.requesters.remove(requester)


def leave_the_list_in_the_admin(agent, requester, listed, admin_client):
    admin_client.post(
        reverse("admin:reststroke_agent_change", args=[agent.pk]),
        {
            "name": agent.name,
            "is_active": "on",
            "requesters": list(
                agent.requesters.exclude(pk=requester.pk).values_list("pk", flat=True)
            ),
            "requester_groups": [],
        },
    )


def group_leaves_the_list(agent, requester, listed, admin_client):
    agent.requester_groups.remove(listed)


def group_is_deleted(agent, requester, listed, admin_client):
    listed.delete()


def person_leaves_the_group(agent, requester, listed, admin_client):
    requester.groups.remove(listed)


def person_leaves_the_group_from_the_group(agent, requester, listed, admin_client):
    listed.user_set.remove(requester)


LEAVING = [
    ("person", True, leave_the_list_as_person),
    ("admin-form", True, leave_the_list_in_the_admin),
    ("group-off", False, group_leaves_the_list),
    ("group-deleted", False, group_is_deleted),
    ("leaves", False, person_leaves_the_group),
    ("reverse", False, person_leaves_the_group_from_the_group),
]
LEAVING_CASES = [
    pytest.param("pending", as_person, leave, id=f"pending-{name}")
    for name, as_person, leave in LEAVING
] + [
    pytest.param(
        "accepted", True, leave_the_list_in_the_admin, id="accepted-admin-form"
    )
]


def list_the_requester(agent, requester, listed, as_person):
    """List the requester as a person, or only through the group ``listed``."""
    agent.requesters.set([requester] if as_person else [])
    agent.requester_groups.set([] if as_person else [listed])
    if not as_person:
        requester.groups.add(listed)


@pytest.mark.parametrize(("state", "as_person", "leave"), LEAVING_CASES)
def test_the_open_calls_of_a_requester_who_leaves_the_list_are_refused_for_good(
    tools, agent, admin_client, state, as_person, leave
):
    if state == "pending":
        Rule.objects.all().delete()
    make_agent("other-agent")
    bystander = make_requester(tools, "bystander")
    requester = make_requester(tools)
    listed = Group.objects.create(name="listed")
    list_the_requester(agent, requester, listed, as_person)
    agent.requesters.add(bystander)
    call = Call.objects.get(pk=arrive().json()["call"])
    kept = Call.objects.get(pk=arrive(requester="bystander").json()["call"])
    other = Call.objects.get(
        pk=arrive(agent_key=agent_key("other-agent"), origin_reference="o-2").json()[
            "call"
        ]
    )
    assert {c.status for c in (call, kept, other)} == {state}
    decider = get_user_model().objects.create_user("decider")
    group = Group.objects.create(name="deciders")
    DecisionRight.objects.create(tool=tools, group=group)
    decider.groups.add(group)

    leave(agent, requester, listed, admin_client)

    expected = {"call": str(call.pk), "answer": "no", "reason": "not_allowed"}
    assert later(call.pk) == expected
    assert forward(call.pk).json() == expected
    with pytest.raises(DecisionRefused):
        decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)
    assert forward(call.pk).json() == expected
    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED
    entries = call.audit_entries.filter(new_status=CallStatus.REFUSED)
    assert [(e.old_status, e.reason_code, e.actor) for e in entries[:1]] == [
        (state, "requester_left_list", None)
    ]
    for untouched in (kept, other):
        untouched.refresh_from_db()
        assert untouched.status == state
        assert untouched.audit_entries.count() == 1


def test_a_requester_who_is_listed_again_does_not_get_the_refused_call_back(
    tools, agent
):
    requester = make_requester(tools)
    call = Call.objects.get(pk=arrive().json()["call"])

    agent.requesters.remove(requester)
    agent.requesters.add(requester)

    expected = {"call": str(call.pk), "answer": "no", "reason": "not_allowed"}
    assert forward(call.pk).json() == expected
    assert later(call.pk) == expected
    assert arrive(origin_reference="o-2").json()["answer"] != "no"


def test_a_requester_who_leaves_the_list_after_the_arrival_read_it_has_no_open_call(
    tools, agent, monkeypatch
):
    requester = make_requester(tools)
    read = Agent.may_act_for
    reads = []

    def leave_after_the_first_read(self, who):
        allowed = read(self, who)
        reads.append(allowed)
        if len(reads) == 1:
            self.requesters.remove(requester)
        return allowed

    monkeypatch.setattr(Agent, "may_act_for", leave_after_the_first_read)

    call = receive_call(
        agent_key=BODY["agent_key"],
        requester="requester",
        server="docs",
        tool="search",
        session_reference="s",
        origin_reference="o",
    )

    assert reads[:2] == [True, False]
    assert call.status == CallStatus.REFUSED
    assert call.audit_entries.get().reason_code == REQUESTER_NOT_ALLOWED
    assert not Call.objects.filter(
        status__in=(CallStatus.PENDING, CallStatus.ACCEPTED)
    ).exists()


@pytest.mark.parametrize("also", ["person", "other-group"])
def test_a_requester_who_stays_in_the_list_keeps_the_open_calls(tools, agent, also):
    Rule.objects.all().delete()
    requester = make_requester(tools)
    listed = Group.objects.create(name="listed")
    second = Group.objects.create(name="second")
    list_the_requester(agent, requester, listed, False)
    if also == "person":
        agent.requesters.add(requester)
    else:
        agent.requester_groups.add(second)
        requester.groups.add(second)
    call = Call.objects.get(pk=arrive().json()["call"])

    agent.requester_groups.remove(listed)
    requester.groups.remove(listed)

    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert call.audit_entries.count() == 1
    assert later(call.pk)["answer"] == "pending"


def from_person_to_group_on_the_agent_page(agent, requester, listed, admin_client):
    """List the requester as a person; after the yield, the page of the agent
    puts a group that holds them in place of the person (persons saved first)."""
    agent.requesters.set([requester])
    agent.requester_groups.clear()
    requester.groups.add(listed)
    yield
    response = admin_client.post(
        reverse("admin:reststroke_agent_change", args=[agent.pk]),
        {"name": agent.name, "is_active": "on", "requester_groups": [listed.pk]},
    )
    assert response.status_code == 302
    assert not agent.requesters.exists()


def to_another_group_on_the_user_page(agent, requester, listed, admin_client):
    """List the requester through a group; after the yield, the page of the
    person moves them to another listed group (``set()`` removes first)."""
    second = Group.objects.create(name="second")
    agent.requesters.clear()
    agent.requester_groups.set([listed, second])
    requester.groups.add(listed)
    yield
    kept = requester.groups.exclude(pk=listed.pk)
    response = admin_client.post(
        reverse("admin:accounts_user_change", args=[requester.pk]),
        {
            "username": requester.username,
            "is_active": "on",
            "date_joined_0": "2026-01-01",
            "date_joined_1": "00:00:00",
            "groups": [*kept.values_list("pk", flat=True), second.pk],
        },
    )
    assert response.status_code == 302
    assert not requester.groups.filter(pk=listed.pk).exists()


def from_a_group_to_another_in_a_nested_block(agent, requester, listed, admin_client):
    """List the requester through a group; after the yield, an inner block
    removes that group and the outer block lists another group that holds them."""
    second = Group.objects.create(name="second")
    agent.requesters.clear()
    agent.requester_groups.set([listed])
    requester.groups.add(listed, second)
    yield
    with one_change():
        with one_change():
            agent.requester_groups.remove(listed)
        agent.requester_groups.add(second)


@pytest.mark.parametrize(
    "move",
    [
        from_person_to_group_on_the_agent_page,
        to_another_group_on_the_user_page,
        from_a_group_to_another_in_a_nested_block,
    ],
    ids=["agent-page", "user-page", "nested-block"],
)
def test_one_save_that_moves_the_requester_to_another_entry_keeps_the_open_calls(
    tools, agent, admin_client, move
):
    requester = make_requester(tools)
    listed = Group.objects.create(name="listed")
    steps = move(agent, requester, listed, admin_client)
    next(steps)
    call = Call.objects.get(pk=arrive().json()["call"])
    assert call.status == CallStatus.ACCEPTED

    next(steps, None)

    assert agent.may_act_for(requester)
    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED
    assert call.audit_entries.count() == 1
