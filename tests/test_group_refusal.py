"""The refusal of several calls: each call has its own decision and its own result."""

from datetime import timedelta

import pytest
from arrival_requests import change_arguments
from django.utils import timezone
from inbox_calls import refused_by_another_person
from inbox_helpers import arrive
from requesters import make_known
from tools import person, reviewed_tool, search_tool

from reststroke.calls.decisions import NOT_REQUESTED
from reststroke.calls.expiries import expire_calls
from reststroke.calls.group_refusal import refuse_calls
from reststroke.models import Agent, AgentToolRight, AuditEntry, Call, Decision
from reststroke.signals import call_refused
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    return make_known(tool, call_right=False)


@pytest.fixture
def decider(tool):
    return person("decider", tool)


def shown(*calls):
    """Return what the page of the group sends for ``calls``."""
    return {call.pk: call.compute_fingerprint() for call in calls}


def test_each_call_gets_its_decision_its_entry_and_its_signal(
    known, decider, rf, django_capture_on_commit_callbacks
):
    calls = [arrive(), arrive()]
    signalled = []

    def receiver(sender, **values):
        signalled.append(values["call_id"])

    call_refused.connect(receiver)
    try:
        with django_capture_on_commit_callbacks(execute=True):
            result = refuse_calls(
                shown(*calls), decider, "other", "Not this week", rf.post("/")
            )
    finally:
        call_refused.disconnect(receiver)

    numbers = [call.pk for call in calls]
    assert (result.refused, result.total) == (numbers, 2)
    decisions = Decision.objects.order_by("call")
    assert list(
        decisions.values_list("call", "outcome", "decided_by", "reason_code", "reason")
    ) == [
        (number, Decision.Outcome.REFUSED, decider.pk, "other", "Not this week")
        for number in numbers
    ]
    entries = AuditEntry.objects.filter(new_status=CallStatus.REFUSED, actor=decider)
    assert list(entries.order_by("call").values_list("call", flat=True)) == numbers
    assert signalled == [str(number) for number in numbers]


def test_a_call_that_is_not_refused_stops_none_of_the_others(known, tool, decider, rf):
    other_tool = reviewed_tool(server="docs", name="write", arguments=tool.arguments)
    AgentToolRight.objects.create(agent=Agent.objects.get(), tool=other_tool)
    first = arrive()
    decided = refused_by_another_person(known, tool, decider)
    expired = arrive()
    Call.objects.filter(pk=expired.pk).update(
        deadline=timezone.now() - timedelta(seconds=1)
    )
    assert expire_calls() == 1
    changed = arrive()
    forbidden = arrive(tool="write")
    last = arrive()
    calls = [first, decided, expired, changed, forbidden, last]
    missing = last.pk + 1
    fingerprints = {**shown(*calls), missing: "0"}
    change_arguments(changed)

    result = refuse_calls(fingerprints, decider, NOT_REQUESTED, "", rf.post("/"))

    assert result.refused == [first.pk, last.pk]
    assert result.closed == [decided.pk, expired.pk]
    assert result.changed == [changed.pk]
    assert result.withheld == [forbidden.pk, missing]
    assert result.total == 7
    waiting = Call.objects.filter(status=CallStatus.PENDING).order_by("pk")
    assert list(waiting) == [changed, forbidden]
