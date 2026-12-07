"""Each call is the call of the agent whose key it carries (#190)."""

import json
import logging
import re
import sys

import pytest
from agents import agent_key, make_agent
from declarations import OPEN
from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.signals import got_request_exception
from django.test import Client
from django.urls import reverse
from django.views.debug import ExceptionReporter
from gate_keys import gate_client
from requesters import make_requester
from rules import rule_in_force
from tools import reviewed_tool

from reststroke import views
from reststroke.calls import arrivals
from reststroke.calls.decisions import DecisionRefused, decide
from reststroke.models import (
    Agent,
    AgentSession,
    AgentToolRight,
    AuditEntry,
    Call,
    Decision,
    DecisionRight,
    Rule,
)
from reststroke.statuses import CallStatus
from reststroke.utils.depth import MAX_DEPTH
from reststroke.utils.keys import key_hash, make_key

pytestmark = pytest.mark.django_db

KEY = agent_key("assistant")
BODY = {
    "agent_key": KEY,
    "requester": "requester",
    "server": "docs",
    "tool": "search",
    "arguments": {"query": "x"},
    "session_reference": "session-1",
    "origin_reference": "origin-1",
}
SHOWN_KEY = re.compile(r"<code>([A-Za-z0-9_-]{43})</code>")


@pytest.fixture
def tool():
    tool = reviewed_tool(
        server="docs", name="search", sends_data_out=False, arguments=OPEN
    )
    make_requester(tool)
    rule_in_force(tool, Rule.Effect.ACCEPT)
    return tool


@pytest.fixture
def admin_client():
    user = get_user_model().objects.create_superuser("admin")
    client = Client()
    client.force_login(user)
    return client


def send(body):
    return gate_client().post(
        reverse("reststroke:arrival"), body, content_type="application/json"
    )


def arrive(**changes):
    return send({**BODY, **changes})


def later(call_id):
    return gate_client().get(reverse("reststroke:answer", args=[call_id])).json()


def stored():
    return [
        list(model.objects.order_by("pk").values())
        for model in (Agent, Call, AuditEntry, Decision, AgentSession, LogEntry)
    ]


def new_key(client, agent):
    page = client.post(reverse("admin:reststroke_agent_key", args=[agent.pk]))
    assert page.status_code == 200
    return page, SHOWN_KEY.search(page.content.decode()).group(1)


def nested(depth):
    value = []
    for _ in range(depth):
        value = [value]
    return value


ARRIVAL_LOGGERS = {"reststroke.arrivals", "reststroke.views"}
NO_KEY = {"error": "invalid_field", "field": "agent_key"}
UNKNOWN = {"error": "unknown_agent"}


@pytest.mark.parametrize(
    ("key", "error", "log"),
    [
        (None, NO_KEY, "the call has no agent key"),
        (agent_key("nobody"), UNKNOWN, "no agent has the key of the call"),
        (key_hash(KEY), UNKNOWN, "no agent has the key of the call"),
        (KEY + "\x00", UNKNOWN, "no agent has the key of the call"),
        (KEY + "\ud800", UNKNOWN, "no agent has the key of the call"),
    ],
    ids=["absent", "unknown", "hash-as-key", "nul", "surrogate"],
)
def test_a_call_with_no_key_or_an_unknown_key_is_an_error_that_stores_nothing(
    tool, caplog, key, error, log
):
    make_agent()
    before = stored()
    body = {k: v for k, v in BODY.items() if k != "agent_key"}
    if key is not None:
        body["agent_key"] = key
    caplog.set_level(logging.INFO)

    # The key is checked before the requester: an unknown name tells nothing.
    for requester in ("requester", "nobody"):
        response = send({**body, "requester": requester})
        assert (response.status_code, response.json()) == (400, error)

    assert stored() == before
    warnings = [r for r in caplog.records if r.name in ARRIVAL_LOGGERS]
    assert [r.getMessage() for r in warnings] == [f"arrival refused: {log}"] * 2
    if isinstance(key, str) and key:
        assert key not in caplog.text
        assert key not in response.content.decode()


def test_the_call_is_the_call_of_the_agent_of_its_key_whatever_name_it_carries(tool):
    assistant = make_agent()
    other = make_agent("other-agent")
    AgentToolRight.objects.create(agent=other, tool=tool)

    response = arrive(agent=other.name)

    call = Call.objects.get(pk=response.json()["call"])
    assert (call.agent, call.session.agent) == (assistant, assistant)
    assert call.status == CallStatus.ACCEPTED
    assert call.audit_entries.get().reason_code == "agent_without_right"


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"arguments": {"query": "a\x00b"}},
        {"arguments": {"query": nested(MAX_DEPTH)}},
        {"requester": "inactive"},
    ],
    ids=["plain", "unstorable", "too-deep", "inactive-requester"],
)
def test_a_disabled_agent_gets_no_with_its_reason_at_arrival_and_later(tool, changes):
    make_agent(is_active=False)
    get_user_model().objects.create_user("inactive", is_active=False)

    response = arrive(**changes)

    call = Call.objects.get()
    expected = {"call": str(call.pk), "answer": "no", "reason": "agent_disabled"}
    assert (response.status_code, response.json()) == (201, expected)
    assert later(call.pk) == expected
    assert call.status == CallStatus.REFUSED
    assert not call.decisions.exists()
    assert call.audit_entries.get().reason_code == "agent_disabled"


@pytest.mark.parametrize(
    ("changes", "error"),
    [({"requester": "nobody"}, "unknown_requester")],
)
def test_a_disabled_agent_still_gets_the_error_of_an_unknown_name(tool, changes, error):
    make_agent(is_active=False)

    response = arrive(**changes)

    assert (response.status_code, response.json()) == (400, {"error": error})
    assert not Call.objects.exists()


def test_an_administrator_adds_disables_and_enables_an_agent_again(tool, admin_client):
    add_url = reverse("admin:reststroke_agent_add")
    listed = [get_user_model().objects.get(username="requester").pk]
    admin_client.post(
        add_url, {"name": "helper", "is_active": "on", "requesters": listed}
    )
    agent = Agent.objects.get(name="helper")
    assert agent.key_hash == ""
    change_url = reverse("admin:reststroke_agent_change", args=[agent.pk])
    key_url = reverse("admin:reststroke_agent_key", args=[agent.pk])
    assert f'href="{key_url}"' in admin_client.get(change_url).content.decode()
    _, key = new_key(admin_client, agent)
    enabled = list(Agent.objects.values())

    admin_client.post(change_url, {"name": "helper", "requesters": listed})
    disabled = arrive(agent_key=key).json()
    admin_client.post(
        change_url, {"name": "helper", "is_active": "on", "requesters": listed}
    )
    again = arrive(agent_key=key, origin_reference="origin-2").json()

    assert (disabled["answer"], disabled["reason"]) == ("no", "agent_disabled")
    assert again["answer"] == "yes"
    assert list(Agent.objects.values()) == enabled


def test_a_new_key_is_shown_once_and_only_its_hash_is_kept(tool, admin_client, caplog):
    caplog.set_level(logging.DEBUG)
    agent = make_agent()
    key_url = reverse("admin:reststroke_agent_key", args=[agent.pk])
    confirm = admin_client.get(key_url)
    assert not SHOWN_KEY.search(confirm.content.decode())
    assert Agent.objects.get().key_hash == key_hash(KEY)

    page, key = new_key(admin_client, agent)
    assert "no-store" in page.headers["Cache-Control"]
    assert Agent.objects.get().key_hash == key_hash(key)
    assert arrive(agent_key=key).status_code == 201
    assert arrive(agent_key=KEY, origin_reference="o-2").json() == UNKNOWN

    later_pages = [
        admin_client.get(url).content.decode()
        for url in (
            key_url,
            reverse("admin:reststroke_agent_change", args=[agent.pk]),
            reverse("admin:reststroke_agent_changelist"),
            reverse("admin:reststroke_agent_history", args=[agent.pk]),
        )
    ]
    assert all(key not in text for text in later_pages)
    assert key not in str(stored())
    assert key not in caplog.text
    assert json.loads(LogEntry.objects.get().change_message) == [
        {"changed": {"fields": ["key"]}}
    ]

    _, second = new_key(admin_client, agent)
    assert second != key
    assert arrive(agent_key=key, origin_reference="o-3").json() == UNKNOWN
    assert arrive(agent_key=second, origin_reference="o-4").status_code == 201


def test_the_page_of_a_new_key_says_in_french_that_the_open_calls_are_refused(
    admin_client,
):
    agent = make_agent()

    page = admin_client.get(
        reverse("admin:reststroke_agent_key", args=[agent.pk]),
        headers={"accept-language": "fr"},
    )

    assert "appels en attente et acceptés sont refusés" in page.content.decode()


@pytest.mark.parametrize(
    ("codename", "status"), [("view_agent", 403), ("change_agent", 200)]
)
def test_making_a_key_needs_the_change_permission(codename, status):
    agent = make_agent()
    user = get_user_model().objects.create_user("staff", is_staff=True)
    user.user_permissions.add(Permission.objects.get(codename=codename))
    client = Client()
    client.force_login(user)

    response = client.post(reverse("admin:reststroke_agent_key", args=[agent.pk]))

    assert response.status_code == status
    assert (Agent.objects.get().key_hash == key_hash(KEY)) == (status == 403)


def fail(*args, **kwargs):
    raise RuntimeError("failure-7f3a")


def fail_in_the_arrival(monkeypatch, admin_client, agent):
    monkeypatch.setattr(views, "receive_call", fail)
    return KEY, arrive


def fail_in_the_key_page(monkeypatch, admin_client, agent):
    made = make_key()
    monkeypatch.setattr("reststroke.models.agents.make_key", lambda: made)
    monkeypatch.setattr("reststroke.admin.agents.render", fail)
    url = reverse("admin:reststroke_agent_key", args=[agent.pk])
    return made, lambda: admin_client.post(url)


@pytest.mark.parametrize("failure", [fail_in_the_arrival, fail_in_the_key_page])
def test_an_error_report_holds_no_agent_key(admin_client, monkeypatch, failure):
    key, send = failure(monkeypatch, admin_client, make_agent())
    reports = []

    def report(sender, request, **kwargs):
        reports.append(ExceptionReporter(request, *sys.exc_info()).get_traceback_html())

    got_request_exception.connect(report)
    try:
        with pytest.raises(RuntimeError, match="failure-7f3a"):
            send()
    finally:
        got_request_exception.disconnect(report)

    # The failure comes after the view has the key, which is not in the report.
    [text] = reports
    assert "failure-7f3a" in text
    assert key not in text
    # The agent has the hash of this key: a key page that fails after it made
    # the key keeps the new hash, so the old key stops.
    assert Agent.objects.get().key_hash == key_hash(key)


def forward(call_id):
    return gate_client().post(
        reverse("reststroke:forward", args=[call_id]),
        {},
        content_type="application/json",
    )


def disable(client, agent):
    client.post(
        reverse("admin:reststroke_agent_change", args=[agent.pk]), {"name": agent.name}
    )


def disable_then_enable(client, agent):
    disable(client, agent)
    client.post(
        reverse("admin:reststroke_agent_change", args=[agent.pk]),
        {"name": agent.name, "is_active": "on"},
    )


def make_new_key(client, agent):
    new_key(client, agent)


@pytest.mark.parametrize(
    ("state", "change", "code"),
    [
        ("pending", disable_then_enable, "agent_disabled"),
        ("pending", make_new_key, "agent_key_changed"),
        ("accepted", disable, "agent_disabled"),
        ("accepted", disable_then_enable, "agent_disabled"),
        ("accepted", make_new_key, "agent_key_changed"),
    ],
    ids=[
        "pending-enabled-again",
        "pending-new-key",
        "accepted-disabled",
        "accepted-enabled-again",
        "accepted-new-key",
    ],
)
def test_the_open_calls_of_an_agent_are_refused_for_good_by_a_change_of_the_agent(
    tool, admin_client, state, change, code
):
    agent = make_agent()
    other = make_agent("other-agent")
    if state == "pending":
        Rule.objects.all().delete()
    call = Call.objects.get(pk=arrive().json()["call"])
    untouched = Call.objects.get(
        pk=arrive(agent_key=agent_key("other-agent")).json()["call"]
    )
    assert call.status == state
    group = Group.objects.create(name="deciders")
    DecisionRight.objects.create(tool=tool, group=group)
    decider = get_user_model().objects.create_user("decider")
    decider.groups.add(group)

    change(admin_client, agent)

    expected = {"call": str(call.pk), "answer": "no", "reason": code}
    assert later(call.pk) == expected
    assert forward(call.pk).json() == expected
    with pytest.raises(DecisionRefused):
        decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)
    assert forward(call.pk).json() == expected
    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED
    entries = call.audit_entries.filter(new_status=CallStatus.REFUSED)
    assert [(e.old_status, e.reason_code, e.actor) for e in entries[:1]] == [
        (state, code, None)
    ]
    assert other.is_active
    untouched.refresh_from_db()
    assert untouched.status == state


def rename_and_save(agent):
    agent.name = "renamed"
    agent.save()


def rename_with_update_fields(agent):
    agent.name = "renamed"
    agent.save(update_fields=["name", "key_hash"])


def load_the_demo_agent_again(agent):
    Agent.objects.update_or_create(
        name=agent.name, defaults={"key_hash": key_hash(KEY), "is_active": True}
    )


@pytest.mark.parametrize(
    "save",
    [rename_and_save, rename_with_update_fields, load_the_demo_agent_again],
    ids=["rename", "rename-with-key-field", "seed-demo"],
)
def test_a_save_that_keeps_the_key_leaves_the_open_calls(tool, save):
    Rule.objects.all().delete()
    agent = make_agent()
    call = Call.objects.get(pk=arrive().json()["call"])
    assert call.status == CallStatus.PENDING

    save(agent)

    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert call.audit_entries.count() == 1


@pytest.mark.parametrize("lookup_of", ["disabled", "new-key"])
def test_an_agent_changed_after_its_lookup_still_gets_the_refusal(
    tool, monkeypatch, lookup_of
):
    make_agent()
    lookup = arrivals._agent_of_key

    def changed_after_lookup(key):
        agent = lookup(key)
        if lookup_of == "disabled":
            Agent.objects.filter(pk=agent.pk).update(is_active=False)
        else:
            Agent.objects.filter(pk=agent.pk).update(key_hash=key_hash("new-key"))
        return agent

    monkeypatch.setattr(arrivals, "_agent_of_key", changed_after_lookup)

    call = arrivals.receive_call(**{**BODY, "agent_key": KEY})

    assert call.status == CallStatus.REFUSED
    code = "agent_disabled" if lookup_of == "disabled" else "agent_key_changed"
    assert call.audit_entries.get().reason_code == code
