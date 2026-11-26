import threading
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from reststroke import arrivals
from reststroke.arrivals import DAILY_LIMIT_REACHED, receive_call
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
    Agent.objects.create(name="assistant")
    return Tool.objects.create(
        server="docs", name="search", sends_data_out=False, arguments=OPEN
    )


def make_user(name, group=None):
    user = get_user_model().objects.create_user(name)
    if group is not None:
        user.groups.add(group)
    return user


def arrive(requester, reference="origin-1"):
    return receive_call(
        agent="assistant",
        requester=requester,
        server="docs",
        tool="search",
        session_reference="session-1",
        origin_reference=reference,
    )


def statuses(requester, count):
    return [arrive(requester, f"origin-{index}").status for index in range(count)]


@override_settings(**{LIMIT: 2})
def test_the_third_call_above_the_rights_is_refused_with_the_code_of_the_limit(tool):
    make_user("alice")
    gate = Client(enforce_csrf_checks=True)
    body = {
        "agent": "assistant",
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
    assert answers[2]["reason"] == DAILY_LIMIT_REACHED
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
def test_calls_within_the_rights_and_calls_of_another_requester_do_not_count(tool):
    group = Group.objects.create(name="callers")
    CallRight.objects.create(tool=tool, group=group)
    make_user("carol", group)
    make_user("alice")
    make_user("bob")

    assert statuses("carol", 3) == [CallStatus.PENDING] * 3
    assert Call.objects.filter(rights_class=Call.RightsClass.WITHIN).count() == 3
    assert statuses("alice", 2) == [CallStatus.PENDING, CallStatus.REFUSED]
    assert statuses("bob", 1) == [CallStatus.PENDING]
    assert statuses("carol", 1) == [CallStatus.PENDING]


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
    Call.objects.update(created_at=midnight + offset)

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
