import threading

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import DatabaseError, connection

from reststroke import decisions
from reststroke.decisions import (
    ALREADY_DECIDED,
    NO_RIGHT_TO_DECIDE,
    DecisionRefused,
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
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

OUTCOMES = [
    (Decision.Outcome.ACCEPTED, CallStatus.ACCEPTED),
    (Decision.Outcome.REFUSED, CallStatus.REFUSED),
]
STATUS_OF_OUTCOME = dict(OUTCOMES)


def make_user(name, group=None, **fields):
    user = get_user_model().objects.create_user(name, **fields)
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
    group = Group.objects.create(name="others")
    DecisionRight.objects.create(tool=write_tool, group=group)
    return make_user("other", group)


@pytest.fixture
def remote(remote_tool):
    group = Group.objects.create(name="remotes")
    DecisionRight.objects.create(tool=remote_tool, group=group)
    return make_user("remote", group)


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
        requester_message="text-message-7f3a",
        justification="text-justification-7f3a",
        evidence="text-evidence-7f3a",
    )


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


@pytest.mark.parametrize(("outcome", "status"), OUTCOMES)
def test_a_decider_decides_and_one_entry_is_written(call, decider, outcome, status):
    decision = decide(call, decider, outcome, reason="reason-7f3a")

    assert decision.decided_by == decider
    assert decision.outcome == outcome
    assert decision.reason == "reason-7f3a"
    assert decision.fingerprint == ""
    assert Call.objects.get(pk=call.pk).status == status
    entry = AuditEntry.objects.get(call=call)
    assert entry.actor == decider
    assert entry.old_status == CallStatus.PENDING
    assert entry.new_status == status
    assert entry.reason_code == ""
    assert entry.fingerprint == ""


@pytest.mark.parametrize("outcome", [outcome for outcome, _ in OUTCOMES])
def test_an_audit_entry_that_cannot_be_written_cancels_the_decision(
    call, decider, monkeypatch, outcome
):
    def failing(self, *args, **kwargs):
        raise DatabaseError("audit entry refused")

    before = stored(call)
    monkeypatch.setattr(AuditEntry, "save", failing)

    with pytest.raises(DatabaseError):
        decide(call, decider, outcome)

    assert stored(call) == before
    assert not Decision.objects.exists()
    assert not AuditEntry.objects.exists()


def test_a_user_with_no_group_is_refused(call, requester):
    before = stored(call)
    with pytest.raises(DecisionRefused) as refused:
        decide(call, requester, Decision.Outcome.ACCEPTED)
    assert refused.value.reason_code == NO_RIGHT_TO_DECIDE
    assert_refused_without_change(call, requester, NO_RIGHT_TO_DECIDE, before)


@pytest.mark.parametrize("outcome", [outcome for outcome, _ in OUTCOMES])
def test_a_right_on_another_tool_is_refused(call, other, outcome):
    before = stored(call)
    with pytest.raises(DecisionRefused) as refused:
        decide(call, other, outcome)
    assert refused.value.reason_code == NO_RIGHT_TO_DECIDE
    assert_refused_without_change(call, other, NO_RIGHT_TO_DECIDE, before)


def test_a_right_on_the_same_tool_name_of_another_server_is_refused(call, remote):
    before = stored(call)
    with pytest.raises(DecisionRefused) as refused:
        decide(call, remote, Decision.Outcome.ACCEPTED)
    assert refused.value.reason_code == NO_RIGHT_TO_DECIDE
    assert_refused_without_change(call, remote, NO_RIGHT_TO_DECIDE, before)


def test_a_second_decision_is_already_decided(call, decider, second_decider):
    decide(call, decider, Decision.Outcome.ACCEPTED)

    with pytest.raises(DecisionRefused) as refused:
        decide(call, second_decider, Decision.Outcome.REFUSED)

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
    decide(call, decider, Decision.Outcome.ACCEPTED)

    with pytest.raises(DecisionRefused) as refused:
        decide(stale, second_decider, Decision.Outcome.REFUSED)

    assert refused.value.reason_code == ALREADY_DECIDED
    assert Decision.objects.filter(call=call).count() == 1


def test_the_right_is_checked_before_the_status(call, decider, other):
    decide(call, decider, Decision.Outcome.ACCEPTED)

    with pytest.raises(DecisionRefused) as refused:
        decide(call, other, Decision.Outcome.REFUSED)

    assert refused.value.reason_code == NO_RIGHT_TO_DECIDE


def test_a_superuser_with_no_group_decides(call):
    superuser = make_user("root", is_superuser=True)
    decision = decide(call, superuser, Decision.Outcome.ACCEPTED)
    assert decision.decided_by == superuser
    assert Call.objects.get(pk=call.pk).status == CallStatus.ACCEPTED


def test_an_inactive_member_is_refused(call, deciders):
    inactive = make_user("inactive", deciders, is_active=False)
    before = stored(call)
    with pytest.raises(DecisionRefused) as refused:
        decide(call, inactive, Decision.Outcome.ACCEPTED)
    assert refused.value.reason_code == NO_RIGHT_TO_DECIDE
    assert_refused_without_change(call, inactive, NO_RIGHT_TO_DECIDE, before)


@pytest.mark.parametrize("who", ["decider", "superuser"])
def test_a_call_with_no_tool_is_refused(call, tool, decider, who):
    user = decider if who == "decider" else make_user("root", is_superuser=True)
    tool.delete()
    call.refresh_from_db()
    assert call.tool is None
    before = stored(call)

    with pytest.raises(DecisionRefused) as refused:
        decide(call, user, Decision.Outcome.ACCEPTED)

    assert refused.value.reason_code == NO_RIGHT_TO_DECIDE
    assert_refused_without_change(call, user, NO_RIGHT_TO_DECIDE, before)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("outcome", [outcome for outcome, _ in OUTCOMES])
def test_two_decisions_at_the_same_time_count_once(
    call, decider, second_decider, monkeypatch, outcome
):
    barrier = threading.Barrier(2, timeout=1)
    original = decisions.can_decide

    def can_decide_then_wait(user, tool):
        result = original(user, tool)
        try:
            barrier.wait()
        except threading.BrokenBarrierError:
            pass
        return result

    monkeypatch.setattr(decisions, "can_decide", can_decide_then_wait)
    results = []

    def run(user, user_outcome):
        try:
            results.append(decide(call, user, user_outcome))
        except Exception as error:  # noqa: BLE001
            results.append(error)
        finally:
            connection.close()

    threads = [
        threading.Thread(target=run, args=(decider, Decision.Outcome.ACCEPTED)),
        threading.Thread(target=run, args=(second_decider, outcome)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert not any(thread.is_alive() for thread in threads)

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
