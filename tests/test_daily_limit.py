import threading
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from agents import agent_key, make_agent
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from gate_keys import gate_client

from reststroke import arrivals
from reststroke.arrivals import DAILY_LIMIT_REACHED, NOT_ALLOWED, receive_call
from reststroke.decisions import DecisionRefused, decide
from reststroke.models import (
    Agent,
    AgentSession,
    Call,
    CallRight,
    Decision,
    DecisionRight,
    Rule,
    Tool,
)
from reststroke.rights import OWN_CALL_ABOVE_RIGHTS
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

LIMIT = "RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT"


@pytest.fixture
def tool():
    make_agent()
    return Tool.objects.create(
        server="docs", name="search", sends_data_out=False, arguments=OPEN
    )


def sees_only_known(user, target):
    return {"known": True, "hidden": False}.get(target)


def make_user(name, group=None):
    user = get_user_model().objects.create_user(name)
    if group is not None:
        user.groups.add(group)
    return user


def arrive(requester, reference="origin-1", tool="search", arguments=None):
    return receive_call(
        agent_key=agent_key("assistant"),
        requester=requester,
        server="docs",
        tool=tool,
        session_reference="session-1",
        origin_reference=reference,
        arguments=arguments,
    )


def statuses(requester, count):
    return [arrive(requester, f"origin-{index}").status for index in range(count)]


@override_settings(**{LIMIT: 2})
def test_the_third_call_above_the_rights_is_refused_with_the_code_of_the_limit(tool):
    make_user("alice")
    gate = gate_client(enforce_csrf_checks=True)
    body = {
        "agent_key": agent_key("assistant"),
        "requester": "alice",
        "server": "docs",
        "tool": "search",
        "session_reference": "session-1",
    }

    answers = [
        gate.post(
            reverse("reststroke:arrival"),
            {**body, "origin_reference": f"origin-{index}"},
            content_type="application/json",
        ).json()
        for index in range(3)
    ]

    assert [answer["answer"] for answer in answers] == ["pending", "pending", "no"]
    assert answers[2]["reason"] == NOT_ALLOWED
    refused = Call.objects.get(pk=answers[2]["call"])
    assert refused.status == CallStatus.REFUSED
    assert refused.rights_class == ""
    assert not refused.decisions.exists()
    assert refused.audit_entries.get().reason_code == DAILY_LIMIT_REACHED
    later = gate.get(reverse("reststroke:answer", args=[refused.pk])).json()
    assert later == answers[2]


def test_the_default_limit_is_1000_calls_a_day(tool):
    alice = make_user("alice")
    agent = Agent.objects.get()
    session = AgentSession.objects.create(agent=agent, reference="session-1")
    Call.objects.bulk_create(
        Call(
            agent=agent,
            requester=alice,
            tool=tool,
            tool_name="search",
            server_name="docs",
            session=session,
            origin_reference=f"old-{index}",
            fingerprint="f" * 64,
            rights_class=Call.RightsClass.ABOVE,
        )
        for index in range(999)
    )

    assert statuses("alice", 2) == [CallStatus.PENDING, CallStatus.REFUSED]


@override_settings(**{LIMIT: 1})
def test_calls_within_the_rights_and_calls_refused_at_entry_do_not_count(tool):
    lookup = Tool.objects.create(
        server="docs",
        name="lookup",
        sends_data_out=False,
        arguments={"q": {"type": "string", "max_length": 3}},
    )
    group = Group.objects.create(name="callers")
    CallRight.objects.create(tool=lookup, group=group)
    make_user("alice", group)
    make_user("bob")

    within = [arrive("alice", f"within-{n}", "lookup", {"q": "ok"}) for n in range(3)]
    at_entry = arrive("alice", "too-long", "lookup", {"q": "too long"})
    assert [call.rights_class for call in within] == [Call.RightsClass.WITHIN] * 3
    assert at_entry.status == CallStatus.REFUSED
    assert at_entry.rights_class == ""

    assert arrive("alice", "above-1").status == CallStatus.PENDING
    assert arrive("alice", "above-2").status == CallStatus.REFUSED
    assert arrive("bob", "bob-1").status == CallStatus.PENDING


@override_settings(
    **{LIMIT: 1},
    RESTSTROKE_TARGET_VISIBILITY={"docs/read": f"{__name__}.sees_only_known"},
)
@pytest.mark.parametrize(
    ("record", "active", "reason"),
    [
        ("too long a value", True, "text_too_long"),
        ("known", False, "inactive_requester"),
        ("hidden", True, "target_not_visible"),
        ("known", True, DAILY_LIMIT_REACHED),
    ],
    ids=["argument", "requester", "target", "rule"],
)
def test_at_the_limit_the_checks_keep_their_order(record, active, reason):
    make_agent()
    read = Tool.objects.create(
        server="docs",
        name="read",
        sends_data_out=False,
        arguments={"record": {"type": "string", "target": True, "max_length": 8}},
    )
    Rule.objects.create(tool=read, effect=Rule.Effect.REFUSE, argument="", value="")
    alice = make_user("alice")
    first = arrive("alice", "origin-first", "read", {"record": "known"})
    assert first.decisions.get().reason == "refused_by_rule"
    alice.is_active = active
    alice.save()

    call = arrive("alice", "origin-second", "read", {"record": record})

    assert call.status == CallStatus.REFUSED
    assert call.audit_entries.get().reason_code == reason
    assert not call.decisions.exists()


@pytest.mark.parametrize(
    ("offset", "status"),
    [
        (timedelta(0), CallStatus.REFUSED),
        (-timedelta(microseconds=1), CallStatus.PENDING),
    ],
    ids=["at midnight", "just before midnight"],
)
@override_settings(**{LIMIT: 1})
def test_the_day_starts_at_midnight_and_a_call_refused_by_a_rule_counts(
    tool, offset, status
):
    make_user("alice")
    Rule.objects.create(tool=tool, effect=Rule.Effect.REFUSE, argument="", value="")
    first = arrive("alice", "origin-first")
    assert first.status == CallStatus.REFUSED
    assert first.rights_class == Call.RightsClass.ABOVE
    assert first.decisions.get().reason == "refused_by_rule"
    Rule.objects.all().delete()
    assert arrive("alice", "origin-second").status == CallStatus.REFUSED
    paris = ZoneInfo("Europe/Paris")
    midnight = datetime.combine(
        timezone.now().astimezone(paris).date(), time.min, tzinfo=paris
    )
    Call.objects.filter(pk=first.pk).update(created_at=midnight + offset)

    assert arrive("alice", "origin-third").status == status


@pytest.mark.django_db(transaction=True)
@override_settings(**{LIMIT: 1})
def test_two_arrivals_at_once_cannot_both_pass_the_last_call(tool, monkeypatch):
    make_user("alice")
    barrier = threading.Barrier(2, timeout=1)
    original = arrivals.can_make_call

    def check_then_wait(*args, **kwargs):
        result = original(*args, **kwargs)
        try:
            barrier.wait()
        except threading.BrokenBarrierError:
            pass
        return result

    monkeypatch.setattr(arrivals, "can_make_call", check_then_wait)
    calls = []

    def run(reference):
        try:
            calls.append(arrive("alice", reference))
        except Exception as error:  # noqa: BLE001
            calls.append(error)
        finally:
            connection.close()

    threads = [threading.Thread(target=run, args=(f"origin-{n}",)) for n in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert not any(thread.is_alive() for thread in threads)

    assert all(isinstance(call, Call) for call in calls)
    assert sorted(call.status for call in calls) == [
        CallStatus.PENDING,
        CallStatus.REFUSED,
    ]


@pytest.mark.django_db(transaction=True)
def test_an_arrival_within_the_rights_does_not_deadlock_with_one_above_them(
    tool, monkeypatch
):
    lookup = Tool.objects.create(
        server="docs", name="lookup", sends_data_out=False, arguments=OPEN
    )
    group = Group.objects.create(name="callers")
    CallRight.objects.create(tool=lookup, group=group)
    make_user("alice", group)
    locked = threading.Event()
    inserted = threading.Event()
    original = arrivals._daily_limit_reached
    fingerprint = Call.compute_fingerprint

    def hold_the_lock(requester):
        result = original(requester)
        locked.set()
        assert inserted.wait(timeout=10)
        return result

    # The arrival computes the fingerprint after it inserts the session.
    def mark_inserted(call):
        inserted.set()
        return fingerprint(call)

    monkeypatch.setattr(arrivals, "_daily_limit_reached", hold_the_lock)
    monkeypatch.setattr(Call, "compute_fingerprint", mark_inserted)
    calls = {}

    def run(name, tool_name):
        try:
            if name == "within":
                assert locked.wait(timeout=10)
            calls[name] = arrive("alice", name, tool_name)
        except Exception as error:  # noqa: BLE001
            calls[name] = error
        finally:
            connection.close()

    threads = [
        threading.Thread(target=run, args=("above", "search")),
        threading.Thread(target=run, args=("within", "lookup")),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    assert not any(thread.is_alive() for thread in threads)

    assert {name: type(call) for name, call in calls.items()} == {
        "above": Call,
        "within": Call,
    }
    assert calls["above"].rights_class == Call.RightsClass.ABOVE
    assert calls["within"].rights_class == Call.RightsClass.WITHIN


@override_settings(**{LIMIT: 1})
@pytest.mark.parametrize(
    "outcome", [Decision.Outcome.ACCEPTED, Decision.Outcome.REFUSED]
)
def test_a_requester_who_gets_the_right_to_decide_later_cannot_decide_the_call(
    tool, outcome
):
    alice = make_user("alice")
    call = arrive("alice")
    assert call.rights_class == Call.RightsClass.ABOVE
    group = Group.objects.create(name="deciders")
    DecisionRight.objects.create(tool=tool, group=group)
    alice.groups.add(group)

    with pytest.raises(DecisionRefused) as refused:
        decide(call, alice, outcome, fingerprint=call.fingerprint)

    assert refused.value.reason_code == OWN_CALL_ABOVE_RIGHTS
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    other = make_user("other", group)
    decide(call, other, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)
    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED
    # A person who can decide the calls to the tool can make them, so the next
    # call is above the rights only without that right.
    alice.groups.remove(group)
    after = arrive("alice", "origin-2")
    assert after.audit_entries.get().reason_code == DAILY_LIMIT_REACHED
