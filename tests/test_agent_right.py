import pytest
from agents import DEMO_AGENT_KEY, agent_key, make_agent
from django.core.management import call_command

from reststroke.arrivals import receive_call
from reststroke.models import Decision
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

STRANGER = "stranger"
STRANGER_KEY = agent_key(STRANGER)
CREDIT_NOTE = {"invoice": "F-2026-001", "amount": "10", "reason": "x"}


@pytest.fixture
def demo():
    call_command("seed_demo", verbosity=0)
    make_agent(STRANGER)


def arrive(tool, key=STRANGER_KEY, arguments=None):
    return receive_call(
        agent_key=key,
        requester="alice",
        server="billing",
        tool=tool,
        session_reference="session-1",
        origin_reference="origin-1",
        arguments=arguments or {},
    )


def test_an_agent_without_the_right_is_refused_by_a_refuse_rule(demo):
    call = arrive("list_customer_names", arguments={"include": "contacts"})

    assert call.status == CallStatus.REFUSED
    refusal = call.decisions.get()
    assert (refusal.outcome, refusal.reason) == (
        Decision.Outcome.REFUSED,
        "refused_by_rule",
    )
    assert call.audit_entries.get().reason_code == ""


def test_an_agent_without_the_right_waits_when_no_rule_applies(demo):
    call = arrive("issue_credit_note", arguments=CREDIT_NOTE)

    assert call.status == CallStatus.PENDING
    assert call.audit_entries.get().reason_code == ""


def test_an_accept_rule_passes_an_agent_without_the_right_and_the_audit_says_it(demo):
    call = arrive("list_customer_names")

    assert call.status == CallStatus.ACCEPTED
    decision = call.decisions.get()
    assert (decision.outcome, decision.decided_by) == (
        Decision.Outcome.ACCEPTED,
        None,
    )
    assert call.audit_entries.get().reason_code == "agent_without_right"


def test_an_agent_with_the_right_leaves_no_such_code(demo):
    call = arrive("list_customer_names", key=DEMO_AGENT_KEY)

    assert call.status == CallStatus.ACCEPTED
    assert call.audit_entries.get().reason_code == ""
