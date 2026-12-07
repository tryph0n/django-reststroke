import importlib

import pytest
from agents import agent_key, make_agent
from declarations import OPEN
from django.apps import apps
from django.contrib.auth import get_user_model
from django.urls import reverse
from requesters import make_requester
from tools import reviewed_tool

from reststroke.calls import arrivals
from reststroke.models import (
    AgentToolRight,
    Call,
    Decision,
    Rule,
    RuleActivation,
    RuleVersion,
)
from reststroke.rules.activations import activate_rule
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

BODY = {
    "agent_key": agent_key("assistant"),
    "requester": "requester",
    "server": "docs",
    "tool": "search",
    "arguments": {"query": "été"},
    "session_reference": "session-1",
    "origin_reference": "origin-1",
}
ACCEPT = Rule.Effect.ACCEPT
REFUSE = Rule.Effect.REFUSE
BUDGET = "daily_budget_used_up"


@pytest.fixture
def tool():
    return reviewed_tool(
        server="docs", name="search", sends_data_out=False, arguments=OPEN
    )


@pytest.fixture
def known(tool):
    agent = make_agent()
    AgentToolRight.objects.create(agent=agent, tool=tool)
    make_requester(tool)


@pytest.fixture
def people():
    users = get_user_model().objects
    return (
        users.create_superuser("author"),
        users.create_superuser("second"),
    )


def arrive(gate, n):
    response = gate.post(
        reverse("reststroke:arrival"),
        {**BODY, "origin_reference": f"origin-{n}"},
        content_type="application/json",
    )
    assert response.status_code == 201
    return Call.objects.get(origin_reference=f"origin-{n}")


def propose(rule, people, effect, daily_budget=None):
    rule.refresh_from_db()
    rule.proposed_effect = effect
    rule.proposed_daily_budget = daily_budget
    rule.proposed_by = people[0]
    rule.save()


def propose_and_activate(rule, people, effect, daily_budget=None):
    propose(rule, people, effect, daily_budget)
    return activate_rule(
        rule,
        people[1],
        effect=effect,
        argument="",
        value="",
        daily_budget=daily_budget,
    )


def test_each_activation_adds_a_version_and_the_audit_cites_the_one_that_decided(
    gate, known, tool, people
):
    rule = Rule.objects.create(tool=tool, proposed_effect=ACCEPT)
    first = propose_and_activate(rule, people, ACCEPT)
    first_call = arrive(gate, 1)

    rule.refresh_from_db()
    propose(rule, people, REFUSE)
    waiting_call = arrive(gate, 2)
    second = propose_and_activate(rule, people, REFUSE)
    refused_call = arrive(gate, 3)

    assert [first.rule_version, second.rule_version] == [1, 2]
    assert [
        (v.number, v.effect, v.author) for v in RuleVersion.objects.order_by("number")
    ] == [(1, ACCEPT, people[0]), (2, REFUSE, people[0])]
    cited = [
        call.audit_entries.get().rule_version
        for call in (first_call, waiting_call, refused_call)
    ]
    assert cited == [1, 1, 2]
    assert first_call.decisions.get().rule_version == 1
    assert refused_call.decisions.get().rule_version == 2
    assert Rule.objects.get().version == 2


def test_a_text_in_force_written_outside_an_activation_is_cited_with_no_version(
    gate, known, tool
):
    Rule.objects.create(tool=tool, effect=ACCEPT, proposed_effect=ACCEPT)

    call = arrive(gate, 1)

    cited = (call.audit_entries.get().rule_version, call.decisions.get().rule_version)
    assert cited == (None, None)


def test_the_budget_counts_each_version_of_the_rule(gate, known, tool, people):
    rule = Rule.objects.create(tool=tool, proposed_effect=ACCEPT)
    propose_and_activate(rule, people, ACCEPT, daily_budget=2)
    arrive(gate, 1)
    arrive(gate, 2)

    propose_and_activate(rule, people, ACCEPT, daily_budget=2)
    over = arrive(gate, 3)

    entry = over.audit_entries.get()
    assert (entry.rule, entry.rule_version, entry.reason_code) == (
        str(rule.pk),
        2,
        BUDGET,
    )
    assert Decision.objects.filter(rule=str(rule.pk)).count() == 2


@pytest.mark.parametrize(
    ("first_budget", "new_budget", "status", "reason_code"),
    [
        (10, 1, CallStatus.PENDING, BUDGET),
        (2, None, CallStatus.ACCEPTED, ""),
    ],
)
def test_a_text_activated_while_a_call_is_decided_is_the_one_cited(
    gate,
    known,
    tool,
    people,
    monkeypatch,
    first_budget,
    new_budget,
    status,
    reason_code,
):
    rule = Rule.objects.create(tool=tool, proposed_effect=ACCEPT)
    propose_and_activate(rule, people, ACCEPT, daily_budget=first_budget)
    arrive(gate, 1)
    arrive(gate, 2)
    propose(rule, people, ACCEPT, daily_budget=new_budget)
    original = arrivals.target_refusal

    def activate_after_the_read(*args, **kwargs):
        activate_rule(
            rule,
            people[1],
            effect=ACCEPT,
            argument="",
            value="",
            daily_budget=new_budget,
        )
        return original(*args, **kwargs)

    monkeypatch.setattr(arrivals, "target_refusal", activate_after_the_read)
    call = arrive(gate, 3)

    entry = call.audit_entries.get()
    cited = RuleVersion.objects.get(rule=entry.rule, number=entry.rule_version)
    assert (call.status, entry.reason_code) == (status, reason_code)
    assert (cited.number, cited.daily_budget) == (2, new_budget)


def test_the_page_of_a_call_still_links_a_rule_cited_with_a_version(
    admin_client, gate, known, tool, people
):
    rule = Rule.objects.create(tool=tool, proposed_effect=ACCEPT)
    propose_and_activate(rule, people, ACCEPT)
    propose_and_activate(rule, people, ACCEPT)
    call = arrive(gate, 1)
    assert call.decisions.get().rule_version == 2

    page = admin_client.get(reverse("admin:reststroke_call_change", args=[call.pk]))

    link = reverse("admin:reststroke_rule_change", args=[rule.pk])
    assert link in page.content.decode()


def test_the_versions_stay_unchanged_when_the_rule_is_deleted(tool, people):
    rule = Rule.objects.create(tool=tool, proposed_effect=ACCEPT)
    propose_and_activate(rule, people, ACCEPT)
    before = list(RuleVersion.objects.values())

    rule.delete()

    assert list(RuleVersion.objects.values()) == before


def test_a_rule_in_force_before_the_versions_gets_version_one(tool, people):
    migration = importlib.import_module("reststroke.migrations.0005_rule_versions")
    active = Rule.objects.create(
        tool=tool, effect=REFUSE, argument="a", value="b", proposed_effect=REFUSE
    )
    unrecorded = Rule.objects.create(
        tool=tool, effect=ACCEPT, daily_budget=3, proposed_effect=ACCEPT
    )
    waiting = Rule.objects.create(tool=tool, proposed_effect=ACCEPT)
    for actor, author in ((people[0], people[1]), (people[1], people[0])):
        RuleActivation.objects.create(
            rule=str(active.pk), actor=actor, author=author, by_superuser_alone=False
        )

    migration.give_a_first_version(apps, None)

    versions = {rule.pk: rule.version for rule in Rule.objects.all()}
    assert versions == {active.pk: 1, unrecorded.pk: 1, waiting.pk: 0}
    texts = {
        version.rule: (
            version.number,
            version.effect,
            version.argument,
            version.value,
            version.daily_budget,
            version.author,
        )
        for version in RuleVersion.objects.all()
    }
    assert texts == {
        str(active.pk): (1, REFUSE, "a", "b", None, people[0]),
        str(unrecorded.pk): (1, ACCEPT, "", "", 3, None),
    }
    assert set(RuleActivation.objects.values_list("rule_version", flat=True)) == {None}
