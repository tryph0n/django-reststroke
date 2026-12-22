from datetime import datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from django.contrib.auth.models import Group
from tools import person, search_tool

from reststroke.models import (
    Agent,
    AgentSession,
    AgentStateEntry,
    Call,
    DecisionRightEntry,
    GroupMembershipEntry,
    PersonStatusEntry,
    RuleActivation,
    RuleRemoval,
    RuleVersion,
    TeamManagerEntry,
    ToolApprovalsEntry,
    ToolMarkEntry,
    ToolReview,
)

PARIS = ZoneInfo("Europe/Paris")
NOW = datetime(2026, 6, 15, 10, 0, tzinfo=PARIS)
# The cut of a retention of 0 days; one day earlier for 1 day.
MIDNIGHT = datetime(2026, 6, 15, 0, 0, tzinfo=PARIS)
SECOND = timedelta(seconds=1)

PLAIN = (
    "toolmarkentry",
    "toolapprovalsentry",
    "ruleactivation",
    "ruleremoval",
    "decisionrightentry",
    "groupmembershipentry",
    "personstatusentry",
    "teammanagerentry",
    "agentstateentry",
)


@pytest.fixture
def world(db):
    alice = person("alice")
    bob = person("bob")
    return {
        "alice": alice,
        "bob": bob,
        "tool": search_tool(),
        "agent": Agent.objects.create(name="helper"),
        "group": Group.objects.create(name="deciders"),
    }


def plain_row(name, at, world):
    alice, tool = world["alice"], world["tool"]
    names = {"server_name": "docs", "tool_name": "search"}
    return {
        "toolmarkentry": lambda: ToolMarkEntry.objects.create(
            created_at=at, tool=tool, actor=alice, sends_data_out=True, **names
        ),
        "toolapprovalsentry": lambda: ToolApprovalsEntry.objects.create(
            created_at=at, tool=tool, actor=alice, approvals_needed=2, **names
        ),
        "ruleactivation": lambda: RuleActivation.objects.create(
            created_at=at,
            rule="1",
            actor=world["bob"],
            author=alice,
            by_superuser_alone=False,
        ),
        "ruleremoval": lambda: RuleRemoval.objects.create(
            created_at=at, rule="1", person=alice, actor=alice, **names
        ),
        "decisionrightentry": lambda: DecisionRightEntry.objects.create(
            created_at=at,
            kind=DecisionRightEntry.Kind.DECIDE,
            granted=True,
            tool=tool,
            group=world["group"],
            group_name="deciders",
            actor=alice,
            **names,
        ),
        "groupmembershipentry": lambda: GroupMembershipEntry.objects.create(
            created_at=at,
            person=alice,
            group=None,
            group_name="g",
            added=True,
            actor=alice,
        ),
        "personstatusentry": lambda: PersonStatusEntry.objects.create(
            created_at=at,
            person=alice,
            flag=PersonStatusEntry.Flag.ACTIVE,
            is_set=False,
            actor=alice,
        ),
        "teammanagerentry": lambda: TeamManagerEntry.objects.create(
            created_at=at,
            group=None,
            group_name="g",
            person=alice,
            named=True,
            actor=alice,
        ),
        "agentstateentry": lambda: AgentStateEntry.objects.create(
            created_at=at,
            agent=world["agent"],
            agent_name="helper",
            is_active=False,
            actor=alice,
        ),
    }[name]()


def review(at, world, tool=True, seen=None):
    return ToolReview.objects.create(
        created_at=at,
        tool=world["tool"] if tool else None,
        server_name="docs",
        tool_name="search",
        actor=world["alice"],
        fingerprint="a" * 64,
        seen=seen or {},
    )


def version(rule, number, at, world):
    return RuleVersion.objects.create(
        created_at=at,
        rule=rule,
        number=number,
        effect="accept",
        author=world["alice"],
    )


def a_call(world, **fields):
    return Call.objects.create(
        agent=world["agent"],
        requester=world["alice"],
        tool=world["tool"],
        tool_name="search",
        server_name="docs",
        session=AgentSession.objects.create(
            agent=world["agent"], reference=uuid4().hex
        ),
        origin_reference="o",
        fingerprint="f" * 64,
        **fields,
    )


def pks(model):
    return set(model.objects.values_list("pk", flat=True))
