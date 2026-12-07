import html
import re
from datetime import UTC, date, datetime

import pytest
from agents import agent_key, make_agent
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext
from requesters import make_requester
from tools import reviewed_tool

from reststroke.calls import arrivals
from reststroke.models import (
    AgentToolRight,
    Call,
    Decision,
    Rule,
    RuleRight,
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
ASK = Rule.Effect.ASK
ACTIVE = Rule.Mode.ACTIVE
OBSERVATION = Rule.Mode.OBSERVATION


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
    return users.create_superuser("author"), users.create_superuser("second")


def arrive(gate, n=1, arguments=None):
    body = {**BODY, "origin_reference": f"origin-{n}"}
    if arguments is not None:
        body["arguments"] = arguments
    response = gate.post(
        reverse("reststroke:arrival"), body, content_type="application/json"
    )
    assert response.status_code == 201
    return Call.objects.get(origin_reference=f"origin-{n}")


def propose(rule, author, **fields):
    rule.refresh_from_db()
    for name, value in fields.items():
        setattr(rule, f"proposed_{name}", value)
    rule.proposed_by = author
    rule.save()


def activate(rule, user):
    return activate_rule(
        rule,
        user,
        effect=rule.proposed_effect,
        argument=rule.proposed_argument,
        value=rule.proposed_value,
        daily_budget=rule.proposed_daily_budget,
        start_date=rule.proposed_start_date,
        end_date=rule.proposed_end_date,
        mode=rule.proposed_mode,
    )


def in_force(tool, people, effect, mode=ACTIVE, **fields):
    rule = Rule.objects.create(tool=tool, proposed_effect=effect)
    propose(rule, people[0], effect=effect, mode=mode, **fields)
    activate(rule, people[1])
    rule.refresh_from_db()
    return rule


def observation_records(call):
    return [
        (e.rule, e.rule_version, e.reason_code, e.old_status, e.new_status)
        for e in call.audit_entries.all()[1:]
    ]


@pytest.mark.parametrize(
    ("effect", "active_rule", "answer", "code"),
    [
        pytest.param(ACCEPT, None, CallStatus.PENDING, "observed_accept", id="accept"),
        pytest.param(REFUSE, None, CallStatus.PENDING, "observed_refuse", id="refuse"),
        pytest.param(ASK, None, CallStatus.PENDING, "observed_ask", id="ask"),
        pytest.param(
            REFUSE, ACCEPT, CallStatus.ACCEPTED, "observed_refuse", id="over an accept"
        ),
        pytest.param(
            ACCEPT, REFUSE, CallStatus.REFUSED, "observed_accept", id="under a refuse"
        ),
    ],
)
def test_a_rule_in_observation_changes_no_answer_and_the_audit_records_its_effect(
    gate, known, tool, people, effect, active_rule, answer, code
):
    """The code is the effect of the observed rule alone, whatever decides."""
    if active_rule is not None:
        in_force(tool, people, active_rule)
    observed = in_force(tool, people, effect, OBSERVATION)

    call = arrive(gate)

    assert call.status == answer
    assert observation_records(call) == [(str(observed.pk), 1, code, answer, answer)]
    decided = call.audit_entries.first()
    assert decided.reason_code == ""
    assert (decided.rule == "") == (active_rule is None)
    assert Decision.objects.count() == (0 if active_rule is None else 1)


@pytest.mark.parametrize(
    ("fields", "arguments"),
    [
        pytest.param({"argument": "query", "value": "hiver"}, None, id="no match"),
        pytest.param({"end_date": date(2026, 7, 10)}, None, id="after its end"),
        pytest.param({"start_date": date(2026, 7, 12)}, None, id="before its start"),
    ],
)
def test_a_rule_in_observation_that_does_not_match_records_nothing(
    gate, known, tool, people, monkeypatch, fields, arguments
):
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 7, 11, 12, tzinfo=UTC))
    in_force(tool, people, ACCEPT, OBSERVATION, **fields)

    call = arrive(gate, arguments=arguments)

    assert call.status == CallStatus.PENDING
    assert call.audit_entries.count() == 1


def test_a_rule_in_observation_that_cannot_compare_records_it_and_changes_no_answer(
    gate, known, tool, people
):
    """Active, the failed rule would make the call wait; observed, it decides nothing."""
    in_force(tool, people, ACCEPT)
    observed = in_force(tool, people, ACCEPT, OBSERVATION, argument="query", value="x")

    call = arrive(gate, arguments={"query": 3})

    assert call.status == CallStatus.ACCEPTED
    assert observation_records(call) == [
        (str(observed.pk), 1, "observed_failed", "accepted", "accepted")
    ]


def test_a_call_refused_before_the_rules_has_no_observation_record(
    gate, known, tool, people
):
    in_force(tool, people, ACCEPT, OBSERVATION)

    tool.arguments = {"query": {"type": "string"}}
    tool.save()
    call = arrive(gate, arguments={"unexpected": "x"})

    assert call.status == CallStatus.REFUSED
    assert call.audit_entries.count() == 1


def test_a_rule_in_observation_takes_no_budget_and_ignores_it(
    gate, known, tool, people
):
    """The budget counts acceptances: an observed "accept" has none."""
    rule = in_force(tool, people, ACCEPT, daily_budget=1)
    assert arrive(gate, 1).status == CallStatus.ACCEPTED
    propose(rule, people[0], mode=OBSERVATION)
    activate(rule, people[1])

    call = arrive(gate, 2)

    assert call.status == CallStatus.PENDING
    assert call.audit_entries.first().reason_code == ""
    assert observation_records(call) == [
        (str(rule.pk), 2, "observed_accept", "pending", "pending")
    ]
    assert Decision.objects.count() == 1


def test_the_mode_of_the_locked_row_decides(gate, known, tool, people, monkeypatch):
    """A rule with a budget is judged as locked, not as first read (#192)."""
    rule = in_force(tool, people, ACCEPT, daily_budget=5)
    propose(rule, people[0], mode=OBSERVATION)
    original = arrivals.target_refusal

    def activate_after_the_read(*args, **kwargs):
        activate(rule, people[1])
        return original(*args, **kwargs)

    monkeypatch.setattr(arrivals, "target_refusal", activate_after_the_read)

    call = arrive(gate)

    assert call.status == CallStatus.PENDING
    assert observation_records(call) == [
        (str(rule.pk), 2, "observed_accept", "pending", "pending")
    ]


def test_a_change_of_the_mode_waits_for_a_second_person_in_both_directions(
    gate, known, tool, people
):
    rule = in_force(tool, people, ACCEPT)
    assert arrive(gate, 1).status == CallStatus.ACCEPTED

    propose(rule, people[0], mode=OBSERVATION)
    assert arrive(gate, 2).status == CallStatus.ACCEPTED
    activate(rule, people[1])
    observed = arrive(gate, 3)
    assert observed.status == CallStatus.PENDING

    propose(rule, people[0], mode=ACTIVE)
    assert arrive(gate, 4).status == CallStatus.PENDING
    activate(rule, people[1])
    back = arrive(gate, 5)

    assert back.status == CallStatus.ACCEPTED
    assert back.decisions.get().rule_version == 3
    assert observation_records(observed)[0][1] == 2
    assert [(v.number, v.mode) for v in RuleVersion.objects.all()] == [
        (1, ACTIVE),
        (2, OBSERVATION),
        (3, ACTIVE),
    ]


def make_writer(name, tool):
    user = get_user_model().objects.create_user(name, is_staff=True)
    user.user_permissions.set(
        Permission.objects.filter(
            codename__in=[
                "add_rule",
                "change_rule",
                "view_rule",
                "view_ruleversion",
                "view_call",
                "view_auditentry",
            ],
            content_type__app_label="reststroke",
        )
    )
    group = Group.objects.create(name=f"{name}-group")
    RuleRight.objects.create(tool=tool, group=group)
    user.groups.add(group)
    client = Client()
    client.force_login(user)
    return client


def test_the_mode_goes_from_the_form_through_the_activation_page_to_the_lists(
    gate, known, tool
):
    writer = make_writer("writer", tool)
    second = make_writer("second", tool)
    writer.post(
        reverse("admin:reststroke_rule_add"),
        {
            "tool": tool.pk,
            "proposed_effect": "accept",
            "proposed_argument": "",
            "proposed_value": "",
            "proposed_daily_budget": "",
            "proposed_start_date": "",
            "proposed_end_date": "",
            "proposed_mode": "observation",
        },
    )
    rule = Rule.objects.get()
    url = reverse("admin:reststroke_rule_activate", args=[rule.pk])

    page = second.get(url).text
    assert gettext("mode") in page
    assert "Observation" in page
    sent = dict(re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)"', page))
    assert sent["mode"] == "observation"
    assert second.post(url, sent).status_code == 302

    rule.refresh_from_db()
    assert rule.mode == OBSERVATION
    assert RuleVersion.objects.get().mode == OBSERVATION
    for name in ("rule", "ruleversion"):
        listing = second.get(reverse(f"admin:reststroke_{name}_changelist")).text
        assert '<td class="field-mode">Observation</td>' in listing

    call = arrive(gate)
    call_page = second.get(reverse("admin:reststroke_call_change", args=[call.pk]))
    assert "Une règle en observation aurait accepté l'appel" in html.unescape(
        call_page.text
    )
