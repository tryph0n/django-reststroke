import pytest
from agents import agent_key, make_agent
from django.contrib.auth.models import Group
from django.urls import reverse
from gate_keys import gate_client
from inbox_helpers import url
from requesters import make_requester
from rules import rule_in_force
from tools import client_of, person, search_tool

from reststroke.calls.arrivals import INACTIVE_REQUESTER, receive_call
from reststroke.calls.decisions import DecisionRefused, decide
from reststroke.models import (
    Call,
    Decision,
    OwnCallRight,
    Rule,
)
from reststroke.rights import OWN_CALL_RESERVED
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

KEY = agent_key("assistant")


@pytest.fixture
def tool():
    make_agent()
    return search_tool()


def arrive(requester, server="docs", tool="search", arguments=None, key=KEY):
    return receive_call(
        agent_key=key,
        requester=requester,
        server=server,
        tool=tool,
        session_reference="session-1",
        origin_reference="origin-1",
        arguments=arguments or {},
    )


def test_the_call_of_an_inactive_requester_is_refused_at_entry(tool):
    person("gone", tool, is_active=False)

    call = arrive("gone")

    assert call.status == CallStatus.REFUSED
    assert call.rights_class == ""
    assert not Decision.objects.exists()
    assert call.audit_entries.get().reason_code == INACTIVE_REQUESTER
    body = gate_client().get(reverse("reststroke:answer", args=[call.pk])).json()
    assert body == {"call": str(call.pk), "answer": "no", "reason": INACTIVE_REQUESTER}


def test_a_requester_who_only_decides_the_tool_calls_within_their_rights(tool):
    person("decider", tool)

    call = arrive("decider")

    assert call.rights_class == Call.RightsClass.WITHIN
    assert call.status == CallStatus.PENDING


def test_a_call_above_the_rights_waits_even_when_an_accept_rule_matches(tool):
    person("nobody")
    rule_in_force(tool, Rule.Effect.ACCEPT)

    call = arrive("nobody")

    assert call.rights_class == Call.RightsClass.ABOVE
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    assert call.audit_entries.get().reason_code == "above_rights"


def decided_by(user, call):
    return decide(call, user, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)


def test_a_requester_decides_their_own_call_when_the_tool_reserves_nothing(tool):
    requester = person("requester", tool)
    call = arrive("requester")

    decided_by(requester, call)

    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED


def test_a_reserved_own_call_needs_the_reserved_right_or_another_person(tool):
    requester = person("requester", tool)
    other = person("other", tool)
    reserved = Group.objects.create(name="reserved")
    OwnCallRight.objects.create(tool=tool, group=reserved)
    call = arrive("requester")

    with pytest.raises(DecisionRefused) as refused:
        decided_by(requester, call)
    assert refused.value.reason_code == OWN_CALL_RESERVED
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING

    decided_by(other, call)
    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED


def test_a_requester_with_the_reserved_right_decides_their_own_call(tool):
    requester = person("requester", tool)
    reserved = Group.objects.create(name="reserved")
    OwnCallRight.objects.create(tool=tool, group=reserved)
    requester.groups.add(reserved)
    call = arrive("requester")

    decided_by(requester, call)

    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED


def test_a_decider_accepts_a_call_above_the_rights_where_the_requester_may_not(tool):
    decider = person("decider", tool)
    requester = person("erin")
    call = arrive("erin")
    assert call.rights_class == Call.RightsClass.ABOVE
    requester.groups.set(decider.groups.all())

    with pytest.raises(DecisionRefused):
        decided_by(requester, call)
    decided_by(decider, call)

    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED


@pytest.mark.parametrize(
    ("requester_has_the_call_right", "marked"),
    [(False, True), (True, False)],
    ids=["above", "within"],
)
def test_the_decision_page_marks_only_a_call_above_the_rights(
    tool, requester_has_the_call_right, marked
):
    decider = person("decider", tool)
    if requester_has_the_call_right:
        make_requester(tool, "requester")
    else:
        person("requester")
    call = arrive("requester")

    page = client_of(decider).get(url("decision", call))

    assert page.status_code == 200
    assert ("Au-delà des droits du demandeur" in page.content.decode()) is marked
