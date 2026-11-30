import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction

from reststroke.models import (
    Agent,
    AgentSession,
    AuditEntry,
    Call,
    Decision,
    Tool,
)
from reststroke.statuses import CallStatus

TEXTS = {
    "requester_message": "text-message-7f3a",
    "justification": "text-justification-7f3a",
    "evidence": "text-evidence-7f3a",
}


@pytest.fixture
def requester(db):
    return get_user_model().objects.create_user("requester")


@pytest.fixture
def decider(db):
    return get_user_model().objects.create_user("decider")


@pytest.fixture
def tool(db):
    return Tool.objects.create(server="docs", name="search")


@pytest.fixture
def call(requester, tool):
    agent = Agent.objects.create(name="agent")
    session = AgentSession.objects.create(agent=agent, reference="session-1")
    return Call.objects.create(
        agent=agent,
        requester=requester,
        tool=tool,
        tool_name=tool.name,
        server_name=tool.server,
        arguments={"query": "arguments-7f3a"},
        session=session,
        origin_reference="origin-1",
        rights_class=Call.RightsClass.WITHIN,
        **TEXTS,
    )


def test_a_call_keeps_its_references_and_status_after_a_read(call, requester):
    stored = Call.objects.get(pk=call.pk)
    assert stored.origin_reference == "origin-1"
    assert stored.requester == requester
    assert stored.rights_class == Call.RightsClass.WITHIN
    assert stored.status == CallStatus.PENDING


def test_the_content_can_be_emptied_and_the_references_stay(call, decider):
    call.status = CallStatus.ACCEPTED
    call.save()
    decision = Decision.objects.create(
        call=call,
        outcome=Decision.Outcome.REFUSED,
        decided_by=decider,
        reason="reason-7f3a",
    )
    decided_at = decision.decided_at

    call.arguments = None
    for name in TEXTS:
        setattr(call, name, "")
    call.save()
    decision.reason = ""
    decision.save()

    call = Call.objects.get(pk=call.pk)
    decision = Decision.objects.get(pk=decision.pk)
    assert call.arguments is None
    assert all(getattr(call, name) == "" for name in TEXTS)
    assert call.origin_reference == "origin-1"
    assert call.requester.username == "requester"
    assert decision.reason == ""
    assert decision.decided_by == decider
    assert decision.decided_at == decided_at


def test_an_audit_entry_has_only_references_and_codes(call):
    names = {field.name for field in AuditEntry._meta.concrete_fields}
    assert names == {
        "id",
        "created_at",
        "call",
        "actor",
        "rule",
        "rule_version",
        "old_status",
        "new_status",
        "reason_code",
        "fingerprint",
    }
    entry = AuditEntry.objects.create(
        call=call, new_status=CallStatus.PENDING, reason_code="arrived"
    )
    values = [str(getattr(entry, name)) for name in names]
    for text in (*TEXTS.values(), "arguments-7f3a"):
        assert not any(text in value for value in values)


@pytest.mark.parametrize(
    ("rule", "with_person"),
    [("a-rule", True), ("", False)],
)
def test_a_decision_needs_a_rule_or_a_person_and_not_both(
    call, decider, rule, with_person
):
    with pytest.raises(IntegrityError), transaction.atomic():
        Decision.objects.create(
            call=call,
            outcome=Decision.Outcome.ACCEPTED,
            rule=rule,
            decided_by=decider if with_person else None,
        )


def test_a_decision_by_a_rule_or_by_a_person_is_stored(call, decider):
    Decision.objects.create(call=call, outcome="accepted", rule="a-rule")
    Decision.objects.create(call=call, outcome="refused", decided_by=decider)
    assert call.decisions.count() == 2


def test_a_call_stays_readable_when_its_tool_is_removed(call, tool):
    tool.delete()
    call = Call.objects.get(pk=call.pk)
    assert call.tool is None
    assert call.tool_name == "search"
    assert call.server_name == "docs"
