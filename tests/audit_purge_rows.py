import threading
from contextlib import contextmanager
from datetime import datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from django.contrib.auth.models import Group
from tools import person, search_tool

from reststroke import audit_purge as audit
from reststroke import retention
from reststroke.models import (
    Agent,
    AgentSession,
    AgentStateEntry,
    AuditEntry,
    Call,
    Decision,
    DecisionRightEntry,
    GroupMembershipEntry,
    PersonStatusEntry,
    RuleActivation,
    RuleRemoval,
    RuleVersion,
    TeamManagerEntry,
    ToolApprovalsEntry,
    ToolMainArgumentEntry,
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
    "toolmainargumententry",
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
        "toolmainargumententry": lambda: ToolMainArgumentEntry.objects.create(
            created_at=at,
            tool=tool,
            actor=alice,
            old_argument="",
            old_is_target=False,
            new_argument="query",
            new_is_target=False,
            **names,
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


OLD = MIDNIGHT - timedelta(days=10)


def entry(call, at, status="pending"):
    return AuditEntry.objects.create(
        call=call, created_at=at, new_status=status, old_status=status
    )


def old_call(world, status, outcome="", last=OLD, **fields):
    """Make a call with two entries, the last one at ``last``, and a decision."""
    call = a_call(world)
    Call.objects.filter(pk=call.pk).update(status=status, outcome=outcome, **fields)
    entry(call, OLD - SECOND)
    entry(call, last)
    Decision.objects.create(call=call, outcome="refused", decided_by=world["bob"])
    return call


def stop_on_second_batch(monkeypatch, after_deletes=False):
    """Make the second batch of each locked-batch loop (``retention.in_locked_batches()``) raise, in the purge or the emptying.

    The error comes before the work of the batch, or after it with
    ``after_deletes``, so that the batch rolls back with its work done. Call
    ``monkeypatch.undo()`` to let the next run go on.
    """
    real = retention.in_locked_batches

    def staged(candidates, handle):
        handled = []

        def counted(pks):
            handled.append(1)
            stop = len(handled) == 2
            if stop and not after_deletes:
                raise RuntimeError("stopped")
            result = handle(pks)
            if stop:
                raise RuntimeError("stopped")
            return result

        return real(candidates, counted)

    monkeypatch.setattr(retention, "in_locked_batches", staged)


def hold_after_first_batch(monkeypatch):
    """Hold the first batch of a run after its deletes, before it commits.

    Return the events ``(holding, go_on)``: ``holding`` is set when the batch
    holds its locks, and the batch commits when the test sets ``go_on``.
    """
    real = audit._allow_purge
    holding, go_on, seen = threading.Event(), threading.Event(), []

    @contextmanager
    def held():
        with real():
            yield
        seen.append(1)
        if len(seen) == 1:
            holding.set()
            assert go_on.wait(timeout=20)

    monkeypatch.setattr(audit, "_allow_purge", held)
    return holding, go_on
