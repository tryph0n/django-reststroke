import pytest
from agents import agent_key, make_agent
from tools import person, search_tool

from reststroke.calls.arrivals import INACTIVE_REQUESTER, receive_call
from reststroke.calls.decisions import decide
from reststroke.models import Call, Decision

pytestmark = pytest.mark.django_db


def arrive(requester):
    return receive_call(
        agent_key=agent_key("assistant"),
        requester=requester,
        server="docs",
        tool="search",
        session_reference="session-1",
        origin_reference="origin-1",
        arguments={},
    )


def test_the_entries_of_a_call_above_the_rights_say_who_requested_and_who_accepted():
    make_agent()
    tool = search_tool()
    requester = person("nobody")
    decider = person("decider", tool)
    call = arrive("nobody")

    decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)

    arrival, decision = call.audit_entries.all()
    for entry in (arrival, decision):
        assert entry.requester == requester
        assert entry.origin_reference == "origin-1"
        assert entry.rights_class == Call.RightsClass.ABOVE
    assert arrival.actor is None
    assert decision.actor == decider


def test_the_entry_of_a_call_refused_before_it_is_classed_has_no_class():
    make_agent()
    search_tool()
    person("gone", is_active=False)

    call = arrive("gone")

    entry = call.audit_entries.get()
    assert entry.reason_code == INACTIVE_REQUESTER
    assert entry.requester == call.requester
    assert entry.origin_reference == "origin-1"
    assert entry.rights_class == ""
