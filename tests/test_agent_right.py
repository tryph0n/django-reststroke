import pytest
from agents import agent_key, make_agent
from declarations import OPEN
from rules import rule_in_force
from tools import ready, reviewed_tool, search_tool

from reststroke.calls.arrivals import receive_call
from reststroke.models import Agent, AgentToolRight, Decision, Rule
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

STRANGER = "stranger"
STRANGER_KEY = agent_key(STRANGER)


@pytest.fixture
def tools():
    search = search_tool()
    notes = reviewed_tool(
        server="docs", name="notes", sends_data_out=False, arguments=OPEN
    )
    ready(search, notes)
    make_agent(STRANGER)
    rule_in_force(search, Rule.Effect.ACCEPT)
    rule_in_force(search, Rule.Effect.REFUSE, argument="q", value="contacts")
    return search


def arrive(tool, key=STRANGER_KEY, arguments=None):
    return receive_call(
        agent_key=key,
        requester="requester",
        server="docs",
        tool=tool,
        session_reference="session-1",
        origin_reference="origin-1",
        arguments=arguments or {},
    )


def test_an_agent_without_the_right_is_refused_by_a_refuse_rule(tools):
    call = arrive("search", arguments={"q": "contacts"})

    assert call.status == CallStatus.REFUSED
    refusal = call.decisions.get()
    assert (refusal.outcome, refusal.reason) == (
        Decision.Outcome.REFUSED,
        "refused_by_rule",
    )
    assert call.audit_entries.get().reason_code == ""


def test_an_agent_without_the_right_waits_when_no_rule_applies(tools):
    call = arrive("notes")

    assert call.status == CallStatus.PENDING
    assert call.audit_entries.get().reason_code == ""


def test_an_accept_rule_does_not_pass_an_agent_without_the_right_and_the_call_waits(
    tools,
):
    rule = Rule.objects.get(tool__name="search", in_force__effect=Rule.Effect.ACCEPT)

    call = arrive("search")

    assert call.status == CallStatus.PENDING
    assert not call.decisions.exists()
    entry = call.audit_entries.get()
    assert (entry.rule, entry.reason_code) == (str(rule.pk), "agent_without_right")


def test_an_accept_rule_passes_an_agent_with_the_right(tools):

    AgentToolRight.objects.create(agent=Agent.objects.get(name=STRANGER), tool=tools)

    call = arrive("search")

    assert call.status == CallStatus.ACCEPTED
    decision = call.decisions.get()
    assert (decision.outcome, decision.decided_by) == (
        Decision.Outcome.ACCEPTED,
        None,
    )
    assert call.audit_entries.get().reason_code == ""
