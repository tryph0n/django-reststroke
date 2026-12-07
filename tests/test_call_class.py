import pytest
from agents import DEMO_AGENT_KEY, agent_key, make_agent
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import Client, override_settings
from django.urls import reverse
from gate_keys import gate_client
from rules import rule_in_force
from tools import reviewed_tool

from reststroke.calls.arrivals import INACTIVE_REQUESTER, NOT_ALLOWED, receive_call
from reststroke.calls.decisions import DecisionRefused, decide
from reststroke.models import (
    Call,
    Decision,
    DecisionRight,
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
    return reviewed_tool(
        server="docs", name="search", sends_data_out=False, arguments=OPEN
    )


def make_user(name, tool=None, **fields):
    user = get_user_model().objects.create_user(name, **fields)
    if tool is not None:
        group = Group.objects.create(name=f"deciders-{name}")
        DecisionRight.objects.create(tool=tool, group=group)
        user.groups.add(group)
    return user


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
    make_user("gone", tool, is_active=False)

    call = arrive("gone")

    assert call.status == CallStatus.REFUSED
    assert call.rights_class == ""
    assert not Decision.objects.exists()
    assert call.audit_entries.get().reason_code == INACTIVE_REQUESTER
    body = gate_client().get(reverse("reststroke:answer", args=[call.pk])).json()
    assert body == {"call": str(call.pk), "answer": "no", "reason": NOT_ALLOWED}


def test_a_requester_who_only_decides_the_tool_calls_within_their_rights(tool):
    make_user("decider", tool)

    call = arrive("decider")

    assert call.rights_class == Call.RightsClass.WITHIN
    assert call.status == CallStatus.PENDING


def test_a_call_above_the_rights_waits_even_when_an_accept_rule_matches(tool):
    make_user("nobody")
    rule_in_force(tool, Rule.Effect.ACCEPT)

    call = arrive("nobody")

    assert call.rights_class == Call.RightsClass.ABOVE
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    assert call.audit_entries.get().reason_code == "above_rights"


def decided_by(user, call):
    return decide(call, user, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)


def test_a_requester_decides_their_own_call_when_the_tool_reserves_nothing(tool):
    requester = make_user("requester", tool)
    call = arrive("requester")

    decided_by(requester, call)

    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED


def test_a_reserved_own_call_needs_the_reserved_right_or_another_person(tool):
    requester = make_user("requester", tool)
    other = make_user("other", tool)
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
    requester = make_user("requester", tool)
    reserved = Group.objects.create(name="reserved")
    OwnCallRight.objects.create(tool=tool, group=reserved)
    requester.groups.add(reserved)
    call = arrive("requester")

    decided_by(requester, call)

    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED


@pytest.fixture
def demo():
    call_command("seed_demo", verbosity=0)


def sees_every_invoice(user, target):
    return True


CREDIT_NOTE = {"invoice": "F-2026-001", "amount": "10", "reason": "x"}


@override_settings(
    RESTSTROKE_TARGET_VISIBILITY={
        "billing/issue_credit_note": f"{__name__}.sees_every_invoice"
    }
)
def test_in_the_demo_a_decider_accepts_a_call_above_the_rights_and_sees_the_mark(
    demo,
):
    erin = make_user("erin")
    call = arrive(
        "erin",
        server="billing",
        tool="issue_credit_note",
        key=DEMO_AGENT_KEY,
        arguments=CREDIT_NOTE,
    )
    with pytest.raises(DecisionRefused):
        decided_by(erin, call)
    bob = Client()
    assert bob.login(username="bob", password="demo")

    page = bob.get(reverse("admin:reststroke_call_change", args=[call.pk]))

    assert "Au-delà des droits du demandeur" in page.content.decode()
    decided_by(get_user_model().objects.get(username="bob"), call)
    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED


@override_settings(
    RESTSTROKE_TARGET_VISIBILITY={
        "billing/issue_credit_note": f"{__name__}.sees_every_invoice"
    }
)
@pytest.mark.parametrize(
    ("requester", "marked"), [("erin", True), ("alice", False)], ids=["above", "within"]
)
def test_in_the_demo_the_decision_view_marks_only_a_call_above_the_rights(
    demo, requester, marked
):
    if requester == "erin":
        make_user("erin")
    call = arrive(
        requester,
        server="billing",
        tool="issue_credit_note",
        key=DEMO_AGENT_KEY,
        arguments=CREDIT_NOTE,
    )
    assert call.status == CallStatus.PENDING
    bob = Client()
    assert bob.login(username="bob", password="demo")

    page = bob.get(reverse("admin:reststroke_call_accept", args=[call.pk]))

    assert page.status_code == 200
    assert ("Au-delà des droits du demandeur" in page.content.decode()) is marked


@override_settings(
    RESTSTROKE_TARGET_VISIBILITY={
        "billing/issue_credit_note": f"{__name__}.sees_every_invoice"
    }
)
def test_in_the_demo_a_call_above_the_rights_with_no_decider_stays_pending(demo):
    make_user("erin")
    DecisionRight.objects.filter(tool__name="issue_credit_note").delete()

    call = arrive(
        "erin",
        server="billing",
        tool="issue_credit_note",
        key=DEMO_AGENT_KEY,
        arguments=CREDIT_NOTE,
    )

    assert call.status == CallStatus.PENDING
    assert call.rights_class == Call.RightsClass.ABOVE
    assert not call.decisions.exists()


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [("list_customer_names", {}), ("read_invoice_note", {"invoice": "F-2026-001"})],
)
def test_in_the_demo_the_reads_of_the_demo_requester_still_pass_by_rule(
    demo, tool, arguments
):
    call = arrive(
        "alice",
        server="billing",
        tool=tool,
        key=DEMO_AGENT_KEY,
        arguments=arguments,
    )

    assert call.status == CallStatus.ACCEPTED
    assert call.rights_class == Call.RightsClass.WITHIN
