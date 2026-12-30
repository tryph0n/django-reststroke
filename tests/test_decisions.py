import threading

import pytest
from arrival_requests import change_arguments, change_field
from django.contrib.auth.models import Group
from django.db import DatabaseError
from django.utils import timezone
from race_threads import run_threads
from tools import person

from reststroke import rights
from reststroke.calls.decisions import (
    ALREADY_DECIDED,
    FINGERPRINT_MISMATCH,
    DecisionRefused,
    InvalidReason,
    decide,
)
from reststroke.models import (
    Agent,
    AgentSession,
    AuditEntry,
    Call,
    Decision,
    DecisionRight,
    Tool,
)
from reststroke.rights import NO_RIGHT_TO_DECIDE
from reststroke.statuses import CallStatus
from reststroke.utils.codes import DEADLINE_PASSED

pytestmark = pytest.mark.django_db

OUTCOMES = [
    (Decision.Outcome.ACCEPTED, CallStatus.ACCEPTED),
    (Decision.Outcome.REFUSED, CallStatus.REFUSED),
]
STATUS_OF_OUTCOME = dict(OUTCOMES)


def make_user(name, group=None, **fields):
    user = person(name, **fields)
    if group is not None:
        user.groups.add(group)
    return user


@pytest.fixture
def requester():
    return make_user("requester")


@pytest.fixture
def tool():
    return Tool.objects.create(server="docs", name="search")


@pytest.fixture
def write_tool():
    return Tool.objects.create(server="docs", name="write")


@pytest.fixture
def remote_tool():
    return Tool.objects.create(server="web", name="search")


@pytest.fixture
def deciders(tool):
    group = Group.objects.create(name="deciders")
    DecisionRight.objects.create(tool=tool, group=group)
    return group


@pytest.fixture
def decider(deciders):
    return make_user("decider", deciders)


@pytest.fixture
def second_decider(deciders):
    return make_user("second_decider", deciders)


@pytest.fixture
def other(write_tool):
    return person("other", write_tool)


@pytest.fixture
def remote(remote_tool):
    return person("remote", remote_tool)


@pytest.fixture
def inactive(deciders):
    return make_user("inactive", deciders, is_active=False)


@pytest.fixture
def call(requester, tool):
    agent = Agent.objects.create(name="agent")
    session = AgentSession.objects.create(agent=agent, reference="session-1")
    created = Call(
        agent=agent,
        requester=requester,
        tool=tool,
        tool_name=tool.name,
        server_name=tool.server,
        arguments={"query": "arguments-7f3a"},
        session=session,
        origin_reference="origin-1",
        rights_class=Call.RightsClass.WITHIN,
        requester_message="text-message-7f3a",
        justification="text-justification-7f3a",
        evidence="text-evidence-7f3a",
    )
    created.fingerprint = created.compute_fingerprint()
    created.save()
    return created


def stored(call):
    return Call.objects.values().get(pk=call.pk)


def assert_refused_without_change(call, user, code, before):
    assert not Decision.objects.filter(call=call).exists()
    assert stored(call) == before
    entry = AuditEntry.objects.get(call=call)
    assert entry.actor == user
    assert entry.old_status == before["status"]
    assert entry.new_status == before["status"]
    assert entry.reason_code == code


@pytest.mark.parametrize(
    ("outcome", "status", "code"), [(*OUTCOMES[0], ""), (*OUTCOMES[1], "other")]
)
def test_a_decider_decides_and_one_entry_is_written(
    call, decider, outcome, status, code
):
    decision = decide(
        call,
        decider,
        outcome,
        reason="reason-7f3a",
        fingerprint=call.fingerprint,
        reason_code=code,
    )

    assert decision.decided_by == decider
    assert decision.outcome == outcome
    assert (decision.reason_code, decision.reason) == (code, "reason-7f3a")
    assert Call.objects.get(pk=call.pk).status == status
    entry = AuditEntry.objects.get(call=call)
    assert entry.actor == decider
    assert entry.old_status == CallStatus.PENDING
    assert entry.new_status == status
    assert entry.reason_code == ""
    assert entry.fingerprint == call.fingerprint


@pytest.mark.parametrize("code", ["not_requested", "against_policy"])
def test_a_reason_that_says_enough_alone_needs_no_details(call, decider, code):
    decision = decide(
        call,
        decider,
        Decision.Outcome.REFUSED,
        fingerprint=call.fingerprint,
        reason_code=code,
    )

    assert (decision.reason_code, decision.reason) == (code, "")


@pytest.mark.parametrize(
    ("outcome", "code", "details"),
    [
        (Decision.Outcome.REFUSED, "", "reason-7f3a"),
        (Decision.Outcome.REFUSED, "refused_by_rule", "reason-7f3a"),
        (Decision.Outcome.REFUSED, "other", ""),
        (Decision.Outcome.REFUSED, "other", " \n\u00a0"),
        (Decision.Outcome.REFUSED, "wrong_value", ""),
        (Decision.Outcome.ACCEPTED, "not_requested", ""),
    ],
    ids=[
        "no-code",
        "a-code-that-no-person-chooses",
        "other-without-details",
        "other-with-white-space-only",
        "wrong-value-without-details",
        "an-acceptance-with-a-code",
    ],
)
def test_a_reason_that_cannot_be_stored_leaves_the_call_as_it_was(
    call, decider, outcome, code, details
):
    before = stored(call)

    with pytest.raises(InvalidReason):
        decide(
            call,
            decider,
            outcome,
            details,
            fingerprint=call.fingerprint,
            reason_code=code,
        )

    assert stored(call) == before
    assert not Decision.objects.exists()
    assert not AuditEntry.objects.exists()


def test_a_person_with_no_right_gets_the_refusal_of_the_right_before_the_one_of_the_reason(
    call, other
):
    with pytest.raises(DecisionRefused) as refused:
        decide(call, other, Decision.Outcome.REFUSED, fingerprint=call.fingerprint)

    assert refused.value.reason_code == NO_RIGHT_TO_DECIDE


def test_an_audit_entry_that_cannot_be_written_cancels_the_decision(
    call, decider, monkeypatch
):
    def failing(self, *args, **kwargs):
        raise DatabaseError("audit entry refused")

    before = stored(call)
    monkeypatch.setattr(AuditEntry, "save", failing)

    with pytest.raises(DatabaseError):
        decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)

    assert stored(call) == before
    assert not Decision.objects.exists()
    assert not AuditEntry.objects.exists()


@pytest.mark.parametrize(
    "name",
    ["requester", "other", "remote", "inactive"],
    ids=["no-group", "other-tool", "other-server", "inactive-member"],
)
def test_a_user_with_no_right_on_the_tool_is_refused(call, request, name):
    user = request.getfixturevalue(name)
    before = stored(call)
    with pytest.raises(DecisionRefused) as refused:
        decide(call, user, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)
    assert refused.value.reason_code == NO_RIGHT_TO_DECIDE
    assert_refused_without_change(call, user, NO_RIGHT_TO_DECIDE, before)


def test_a_second_decision_is_already_decided(call, decider, second_decider):
    decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)

    with pytest.raises(DecisionRefused) as refused:
        decide(
            call,
            second_decider,
            Decision.Outcome.REFUSED,
            fingerprint=call.fingerprint,
            reason_code="not_requested",
        )

    assert refused.value.reason_code == ALREADY_DECIDED
    assert Decision.objects.filter(call=call).count() == 1
    assert Call.objects.get(pk=call.pk).status == CallStatus.ACCEPTED
    entry = AuditEntry.objects.filter(call=call).last()
    assert entry.actor == second_decider
    assert entry.reason_code == ALREADY_DECIDED
    assert entry.old_status == CallStatus.ACCEPTED
    assert entry.new_status == CallStatus.ACCEPTED


def test_a_stale_copy_of_the_call_is_already_decided(call, decider, second_decider):
    stale = Call.objects.get(pk=call.pk)
    decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)

    with pytest.raises(DecisionRefused) as refused:
        decide(
            stale,
            second_decider,
            Decision.Outcome.REFUSED,
            fingerprint=stale.fingerprint,
            reason_code="not_requested",
        )

    assert refused.value.reason_code == ALREADY_DECIDED
    assert Decision.objects.filter(call=call).count() == 1


def test_the_right_is_checked_before_the_status(call, decider, other):
    decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)

    with pytest.raises(DecisionRefused) as refused:
        decide(
            call,
            other,
            Decision.Outcome.REFUSED,
            fingerprint=call.fingerprint,
            reason_code="not_requested",
        )

    assert refused.value.reason_code == NO_RIGHT_TO_DECIDE


def test_a_superuser_with_no_group_decides(call):
    superuser = make_user("root", is_superuser=True)
    decision = decide(
        call, superuser, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint
    )
    assert decision.decided_by == superuser
    assert Call.objects.get(pk=call.pk).status == CallStatus.ACCEPTED


def test_a_call_with_no_tool_is_refused(call, tool):
    user = make_user("root", is_superuser=True)
    tool.delete()
    call.refresh_from_db()
    assert call.tool is None
    before = stored(call)

    with pytest.raises(DecisionRefused) as refused:
        decide(call, user, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)

    assert refused.value.reason_code == NO_RIGHT_TO_DECIDE
    assert_refused_without_change(call, user, NO_RIGHT_TO_DECIDE, before)


@pytest.mark.django_db(transaction=True)
def test_two_decisions_at_the_same_time_count_once(
    call, decider, second_decider, monkeypatch
):
    barrier = threading.Barrier(2, timeout=1)
    original = rights.decision_refusal

    def check_the_right_then_wait(user, call, rules):
        result = original(user, call, rules)
        try:
            barrier.wait()
        except threading.BrokenBarrierError:
            pass
        return result

    monkeypatch.setattr(
        "reststroke.calls.decisions.decision_refusal", check_the_right_then_wait
    )
    results = run_threads(
        lambda: decide(
            call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint
        ),
        lambda: decide(
            call,
            second_decider,
            Decision.Outcome.ACCEPTED,
            fingerprint=call.fingerprint,
        ),
        expected=(DecisionRefused,),
    )

    won = [item for item in results if isinstance(item, Decision)]
    lost = [item for item in results if isinstance(item, DecisionRefused)]
    assert len(won) == 1
    assert len(lost) == 1
    assert len(results) == 2
    assert lost[0].reason_code == ALREADY_DECIDED
    assert Decision.objects.filter(call=call).count() == 1
    entries = AuditEntry.objects.filter(call=call)
    assert entries.filter(old_status=CallStatus.PENDING).count() == 1
    assert entries.filter(reason_code=ALREADY_DECIDED).count() == 1
    assert Call.objects.get(pk=call.pk).status == STATUS_OF_OUTCOME[won[0].outcome]


def test_an_acceptance_stores_the_accepted_fingerprint(call, decider):
    decision = decide(
        call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint
    )

    assert decision.fingerprint == call.fingerprint
    assert AuditEntry.objects.get(call=call).fingerprint == decision.fingerprint


def test_a_call_changed_after_it_was_shown_cannot_be_accepted(call, decider):
    shown = call.fingerprint
    changed = change_arguments(call)
    before = stored(call)

    with pytest.raises(DecisionRefused) as refused:
        decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=shown)

    assert refused.value.reason_code == FINGERPRINT_MISMATCH
    assert_refused_without_change(call, decider, FINGERPRINT_MISMATCH, before)
    assert (
        AuditEntry.objects.get(call=call).fingerprint == changed.compute_fingerprint()
    )


def test_the_fingerprint_of_the_changed_call_cannot_accept_it(call, decider):
    new = change_arguments(call).compute_fingerprint()
    before = stored(call)

    with pytest.raises(DecisionRefused) as refused:
        decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=new)

    assert refused.value.reason_code == FINGERPRINT_MISMATCH
    assert_refused_without_change(call, decider, FINGERPRINT_MISMATCH, before)


def test_a_person_can_refuse_the_changed_call_they_see(call, decider):
    new = change_arguments(call).compute_fingerprint()

    decision = decide(
        call,
        decider,
        Decision.Outcome.REFUSED,
        reason="reason-7f3a",
        fingerprint=new,
        reason_code="other",
    )

    assert decision.fingerprint == ""
    assert Call.objects.get(pk=call.pk).status == CallStatus.REFUSED


def test_a_call_past_its_deadline_can_be_refused_but_not_accepted(call, decider):
    change_field(call, deadline=timezone.now())
    before = stored(call)

    with pytest.raises(DecisionRefused) as refused:
        decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)

    assert refused.value.reason_code == DEADLINE_PASSED
    assert_refused_without_change(call, decider, DEADLINE_PASSED, before)
    decide(
        call,
        decider,
        Decision.Outcome.REFUSED,
        fingerprint=call.fingerprint,
        reason_code="not_requested",
    )
    assert Call.objects.get(pk=call.pk).status == CallStatus.REFUSED


@pytest.mark.parametrize("outcome", [outcome for outcome, _ in OUTCOMES])
def test_a_wrong_fingerprint_writes_an_entry_with_a_reason_code(call, decider, outcome):
    before = stored(call)

    with pytest.raises(DecisionRefused) as refused:
        decide(call, decider, outcome, fingerprint="")

    assert refused.value.reason_code == FINGERPRINT_MISMATCH
    assert_refused_without_change(call, decider, FINGERPRINT_MISMATCH, before)
    assert AuditEntry.objects.get(call=call).fingerprint == call.fingerprint


def test_the_right_is_checked_before_the_fingerprint(call, other):
    with pytest.raises(DecisionRefused) as refused:
        decide(call, other, Decision.Outcome.ACCEPTED, fingerprint="0" * 64)

    assert refused.value.reason_code == NO_RIGHT_TO_DECIDE
