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

from reststroke.activations import TEXT_CHANGED, ActivationRefused, activate_rule
from reststroke.models import AgentToolRight, Call, Rule, RuleRight, RuleVersion
from reststroke.rules import evaluate_rules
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
START = date(2026, 7, 10)
END = date(2026, 7, 12)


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


def at(monkeypatch, moment):
    monkeypatch.setattr(timezone, "now", lambda: moment)


def arrive(gate, n=1):
    response = gate.post(
        reverse("reststroke:arrival"),
        {**BODY, "origin_reference": f"origin-{n}"},
        content_type="application/json",
    )
    assert response.status_code == 201
    return response.json()["answer"]


def propose(rule, author, **fields):
    for name, value in fields.items():
        setattr(rule, f"proposed_{name}", value)
    rule.proposed_by = author
    rule.save()


def activate(rule, user, **seen):
    return activate_rule(
        rule,
        user,
        **{
            "effect": rule.proposed_effect,
            "argument": rule.proposed_argument,
            "value": rule.proposed_value,
            "daily_budget": rule.proposed_daily_budget,
            "start_date": rule.proposed_start_date,
            "end_date": rule.proposed_end_date,
            **seen,
        },
    )


@pytest.mark.parametrize(
    ("moment", "answer"),
    [
        pytest.param(
            datetime(2026, 7, 9, 21, 59, 59, tzinfo=UTC), "pending", id="before start"
        ),
        pytest.param(
            datetime(2026, 7, 9, 22, 0, 0, tzinfo=UTC), "yes", id="start is included"
        ),
        pytest.param(
            datetime(2026, 7, 12, 21, 59, 59, tzinfo=UTC), "yes", id="end is included"
        ),
        pytest.param(
            datetime(2026, 7, 12, 22, 0, 0, tzinfo=UTC), "pending", id="after end"
        ),
    ],
)
def test_a_rule_has_effect_from_midnight_of_its_start_to_midnight_after_its_end(
    gate, known, tool, monkeypatch, moment, answer
):
    """The limits are midnights of Paris, not of UTC (the day of the host)."""
    Rule.objects.create(
        tool=tool,
        effect=ACCEPT,
        proposed_effect=ACCEPT,
        start_date=START,
        end_date=END,
    )
    at(monkeypatch, moment)

    assert arrive(gate) == answer


@pytest.mark.parametrize(
    ("start", "end", "today", "has_effect"),
    [
        pytest.param(None, None, date(2026, 7, 11), True, id="no dates"),
        pytest.param(START, None, date(2026, 7, 9), False, id="open end, before"),
        pytest.param(START, None, date(2030, 1, 1), True, id="open end, after start"),
        pytest.param(None, END, date(2026, 7, 13), False, id="open start, after"),
        pytest.param(None, END, date(2000, 1, 1), True, id="open start, before end"),
        pytest.param(END, END, END, True, id="one day"),
    ],
)
@pytest.mark.parametrize("effect", [ACCEPT, REFUSE, ASK])
def test_a_rule_outside_its_dates_is_as_if_it_were_absent(
    effect, start, end, today, has_effect
):
    rule = Rule(
        pk=1, effect=effect, argument="", start_date=start, end_date=end, version=1
    )

    outcome = evaluate_rules(
        [rule], {}, frozenset(), today, sends_data_out=False, to_review=False
    )

    assert (outcome.rule is rule) == has_effect
    if not has_effect:
        assert (outcome.status, outcome.reason_code) == (CallStatus.PENDING, "")


def test_a_rule_that_fails_outside_its_dates_does_not_stop_an_accept_rule():
    failing = Rule(pk=1, effect=ACCEPT, argument="query", end_date=END, version=1)
    accepting = Rule(pk=2, effect=ACCEPT, argument="", version=1)

    outcome = evaluate_rules(
        [failing, accepting],
        {"query": 1},
        frozenset(),
        date(2026, 7, 13),
        sends_data_out=False,
        to_review=False,
    )

    assert (outcome.status, outcome.rule) == (CallStatus.ACCEPTED, accepting)


def test_a_refuse_rule_that_ended_is_not_cited_and_does_not_refuse(
    gate, known, tool, monkeypatch
):
    at(monkeypatch, datetime(2026, 7, 12, 12, tzinfo=UTC))
    Rule.objects.create(
        tool=tool, effect=REFUSE, proposed_effect=REFUSE, end_date=date(2026, 7, 11)
    )
    accept = Rule.objects.create(tool=tool, effect=ACCEPT, proposed_effect=ACCEPT)

    assert arrive(gate) == "yes"
    assert Call.objects.get().audit_entries.get().rule == str(accept.pk)


def test_a_rule_that_ended_before_the_lock_has_no_effect(
    gate, known, tool, monkeypatch
):
    """The dates of the locked row decide, as its text and budget do (#192)."""
    at(monkeypatch, datetime(2026, 7, 12, 12, tzinfo=UTC))
    rule = Rule.objects.create(
        tool=tool, effect=ACCEPT, proposed_effect=ACCEPT, daily_budget=5
    )
    Rule.objects.filter(pk=rule.pk).update(end_date=date(2026, 7, 11))

    assert arrive(gate) == "pending"


def test_a_change_of_the_dates_decides_no_call_until_a_second_person_activates_it(
    gate, known, tool, people, monkeypatch
):
    at(monkeypatch, datetime(2026, 7, 11, 12, tzinfo=UTC))
    rule = Rule.objects.create(tool=tool, proposed_effect=ACCEPT)
    propose(rule, people[0])
    activate(rule, people[1])
    rule.refresh_from_db()
    assert arrive(gate, 1) == "yes"

    propose(rule, people[0], end_date=date(2026, 7, 10))
    assert arrive(gate, 2) == "yes"
    activate(rule, people[1])
    assert arrive(gate, 3) == "pending"

    cited = [
        Call.objects.get(origin_reference=f"origin-{n}")
        .audit_entries.get()
        .rule_version
        for n in (1, 2, 3)
    ]
    assert cited == [1, 1, None]
    assert [
        (v.number, v.start_date, v.end_date) for v in RuleVersion.objects.all()
    ] == [
        (1, None, None),
        (2, None, date(2026, 7, 10)),
    ]


def test_an_activation_refuses_dates_that_are_not_the_waiting_ones(tool, people):
    rule = Rule.objects.create(tool=tool, proposed_effect=ACCEPT)
    propose(rule, people[0], start_date=START, end_date=END)

    with pytest.raises(ActivationRefused) as refused:
        activate(rule, people[1], end_date=date(2099, 1, 1))

    assert refused.value.reason_code == TEXT_CHANGED
    rule.refresh_from_db()
    assert (rule.version, rule.start_date, rule.end_date) == (0, None, None)


def make_writer(name, tool):
    user = get_user_model().objects.create_user(name, is_staff=True)
    user.user_permissions.set(
        Permission.objects.filter(
            codename__in=["add_rule", "change_rule", "view_rule", "view_ruleversion"],
            content_type__app_label="reststroke",
        )
    )
    group = Group.objects.create(name=f"{name}-group")
    RuleRight.objects.create(tool=tool, group=group)
    user.groups.add(group)
    client = Client()
    client.force_login(user)
    return client


def rule_form(tool, **changes):
    return {
        "tool": tool.pk,
        "proposed_effect": "accept",
        "proposed_argument": "",
        "proposed_value": "",
        "proposed_daily_budget": "",
        "proposed_start_date": "",
        "proposed_end_date": "",
        **changes,
    }


def test_the_admin_refuses_an_end_before_the_start_in_french(tool):
    writer = make_writer("writer", tool)

    response = writer.post(
        reverse("admin:reststroke_rule_add"),
        rule_form(
            tool, proposed_start_date="2026-07-12", proposed_end_date="2026-07-11"
        ),
    )

    assert response.status_code == 200
    assert not Rule.objects.exists()
    assert "La date de fin ne peut pas précéder la date de début." in response.text


@pytest.mark.parametrize(
    ("start", "end"),
    [("2026-07-12", "2026-07-12"), ("2026-07-12", ""), ("", "2026-07-11")],
    ids=["one day", "no end", "no start"],
)
def test_the_admin_accepts_a_pair_of_dates_that_is_not_reversed(tool, start, end):
    writer = make_writer("writer", tool)

    response = writer.post(
        reverse("admin:reststroke_rule_add"),
        rule_form(tool, proposed_start_date=start, proposed_end_date=end),
    )

    assert response.status_code == 302
    assert Rule.objects.get().proposed_end_date == (
        date.fromisoformat(end) if end else None
    )


def hidden_inputs(page):
    return dict(re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)"', page))


def test_the_dates_go_from_the_form_through_the_activation_page_to_the_version_list(
    tool,
):
    writer = make_writer("writer", tool)
    second = make_writer("second", tool)
    writer.post(
        reverse("admin:reststroke_rule_add"),
        rule_form(
            tool, proposed_start_date="2026-07-10", proposed_end_date="2026-07-12"
        ),
    )
    rule = Rule.objects.get()
    url = reverse("admin:reststroke_rule_activate", args=[rule.pk])

    sent = hidden_inputs(second.get(url).text)
    response = second.post(url, sent)

    assert response.status_code == 302
    rule.refresh_from_db()
    assert (rule.start_date, rule.end_date) == (START, END)
    version = RuleVersion.objects.get()
    assert (version.start_date, version.end_date) == (START, END)
    listing = second.get(reverse("admin:reststroke_ruleversion_changelist")).text
    assert gettext("start date").capitalize() in listing
    assert "10 juillet 2026" in listing
    assert "12 juillet 2026" in listing
