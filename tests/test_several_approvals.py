import threading

import pytest
from django.urls import reverse
from inbox_calls import accepted_by, waiting_again
from inbox_helpers import arrive
from race_threads import run_threads
from requesters import make_known
from tools import person, search_tool, superuser

from reststroke import rights
from reststroke.calls.decisions import (
    ALREADY_APPROVED,
    ALREADY_DECIDED,
    APPROVAL_RECORDED,
    DecisionRefused,
    decide,
    is_approval,
)
from reststroke.calls.forwards import forward_call
from reststroke.models import AuditEntry, Call, Decision
from reststroke.rights import NO_RIGHT_TO_DECIDE, SUPERUSER_ONLY_DECISION
from reststroke.signals import call_refused
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

ACCEPTED = Decision.Outcome.ACCEPTED
REFUSED = Decision.Outcome.REFUSED


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def first(tool):
    return person("first", tool)


@pytest.fixture
def second(tool):
    return person("second", tool)


@pytest.fixture
def call(tool, first, second):
    make_known(tool, call_right=False)
    created = arrive()
    Call.objects.filter(pk=created.pk).update(approvals_needed=2)
    created.refresh_from_db()
    return created


def act(call, user, outcome):
    return decide(
        call,
        user,
        outcome,
        "no" if outcome == REFUSED else "",
        fingerprint=call.compute_fingerprint(),
    )


def test_two_persons_accept_a_call_that_needs_two_approvals(call, first, second):
    act(call, first, ACCEPTED)

    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert Decision.objects.get().decided_by == first
    entry = AuditEntry.objects.get(reason_code=APPROVAL_RECORDED)
    assert entry.actor == first
    assert (entry.old_status, entry.new_status) == (
        CallStatus.PENDING,
        CallStatus.PENDING,
    )

    act(call, second, ACCEPTED)

    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED
    assert list(Decision.objects.values_list("decided_by", "outcome")) == [
        (first.pk, ACCEPTED),
        (second.pk, ACCEPTED),
    ]
    last = AuditEntry.objects.last()
    assert (last.old_status, last.new_status) == (
        CallStatus.PENDING,
        CallStatus.ACCEPTED,
    )
    assert last.reason_code == ""


def test_the_same_person_cannot_accept_twice_but_can_refuse(call, first):
    act(call, first, ACCEPTED)
    entries_before = AuditEntry.objects.filter(call=call).count()

    with pytest.raises(DecisionRefused) as refused:
        act(call, first, ACCEPTED)

    assert refused.value.reason_code == ALREADY_APPROVED
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert Decision.objects.count() == 1
    assert AuditEntry.objects.filter(call=call).count() == entries_before + 1
    entry = AuditEntry.objects.last()
    assert (entry.reason_code, entry.actor) == (ALREADY_APPROVED, first)
    assert entry.old_status == entry.new_status == CallStatus.PENDING

    act(call, first, REFUSED)

    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED


def test_a_refusal_after_an_acceptance_refuses_the_call_and_sends_the_signal(
    call, first, second, django_capture_on_commit_callbacks
):
    got = []

    def receiver(sender, **values):
        got.append(values)

    call_refused.connect(receiver, weak=False)
    try:
        with django_capture_on_commit_callbacks(execute=True):
            act(call, first, ACCEPTED)
        assert got == []

        with django_capture_on_commit_callbacks(execute=True):
            act(call, second, REFUSED)
    finally:
        call_refused.disconnect(receiver)

    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED
    assert len(got) == 1
    assert got[0]["call_id"] == str(call.pk)
    assert list(Decision.objects.values_list("decided_by", "outcome")) == [
        (first.pk, ACCEPTED),
        (second.pk, REFUSED),
    ]


def a_rule_acceptance(call, first):
    return Decision.objects.create(
        call=call, outcome=ACCEPTED, rule="rule-1", fingerprint=call.fingerprint
    )


def a_stale_acceptance(call, first):
    return Decision.objects.create(
        call=call, outcome=ACCEPTED, decided_by=first, fingerprint="0" * 64
    )


@pytest.mark.parametrize(
    "earlier", [a_rule_acceptance, a_stale_acceptance], ids=["rule", "stale"]
)
def test_only_a_person_acceptance_of_the_current_call_counts_as_an_approval(
    call, first, second, earlier
):
    earlier_decision = earlier(call, first)
    assert not is_approval(earlier_decision, call.compute_fingerprint())

    act(call, first, ACCEPTED)

    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    act(call, second, ACCEPTED)
    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED


def test_a_person_who_accepted_a_call_that_waits_again_can_refuse_it(
    tool, first, second
):
    make_known(tool, call_right=False)
    call = arrive()
    accepted_by(call, first)
    waiting_again(call)
    call.refresh_from_db()
    assert call.approvals_needed == 1

    act(call, first, REFUSED)

    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    ("same_person", "status", "decisions"),
    [(False, CallStatus.ACCEPTED, 2), (True, CallStatus.PENDING, 1)],
    ids=["two-persons", "one-person"],
)
def test_two_acceptances_at_the_same_time_count_right(
    call, first, second, monkeypatch, same_person, status, decisions
):
    barrier = threading.Barrier(2, timeout=1)
    original = rights.can_decide

    def can_decide_then_wait(user, tool):
        result = original(user, tool)
        try:
            barrier.wait()
        except threading.BrokenBarrierError:
            pass
        return result

    monkeypatch.setattr(rights, "can_decide", can_decide_then_wait)
    other = first if same_person else second
    results = run_threads(
        lambda: act(call, first, ACCEPTED),
        lambda: act(call, other, ACCEPTED),
        expected=(DecisionRefused,),
    )

    lost = [item for item in results if isinstance(item, DecisionRefused)]
    assert [item.reason_code for item in lost] == (
        [ALREADY_APPROVED] if same_person else []
    )
    assert Call.objects.get(pk=call.pk).status == status
    assert Decision.objects.filter(call=call).count() == decisions
    accepting = AuditEntry.objects.filter(
        call=call, new_status=CallStatus.ACCEPTED, old_status=CallStatus.PENDING
    )
    assert accepting.count() == (0 if same_person else 1)
    assert not AuditEntry.objects.filter(call=call, reason_code=ALREADY_DECIDED)


def test_the_forward_checks_each_person_who_accepted_and_keeps_a_fact_for_each(
    tool,
):
    make_known(tool, call_right=False)
    first, second = superuser("first"), superuser("second")
    created = arrive()
    Call.objects.filter(pk=created.pk).update(approvals_needed=2)
    created.refresh_from_db()
    act(created, first, ACCEPTED)
    act(created, second, ACCEPTED)

    forwarded, passed = forward_call(created.pk)

    assert passed
    assert forwarded.status == CallStatus.FORWARDED
    facts = AuditEntry.objects.filter(
        call=created, reason_code=SUPERUSER_ONLY_DECISION, actor=None
    ).count()
    assert facts == 2


def test_the_forward_refuses_a_call_when_the_earlier_person_who_accepted_lost_the_right(
    call, first, second
):
    act(call, first, ACCEPTED)
    act(call, second, ACCEPTED)
    first.groups.clear()

    refused, passed = forward_call(call.pk)

    assert not passed
    assert refused.status == CallStatus.REFUSED
    assert refused.audit_entries.last().reason_code == NO_RIGHT_TO_DECIDE


def a_call_for_two_approvals(tool):
    make_known(tool, call_right=False)
    created = arrive()
    Call.objects.filter(pk=created.pk).update(approvals_needed=2)
    created.refresh_from_db()
    return created


def test_the_forward_fact_of_the_superuser_status_names_that_person_and_no_actor(tool):
    root, other = superuser("root"), person("other", tool)
    created = a_call_for_two_approvals(tool)
    act(created, root, ACCEPTED)
    act(created, other, ACCEPTED)

    forward_call(created.pk)

    forward_facts = AuditEntry.objects.filter(
        call=created, reason_code=SUPERUSER_ONLY_DECISION, actor=None
    )
    assert [entry.person for entry in forward_facts] == [root]


@pytest.mark.parametrize(
    ("who_loses", "named"),
    [("second", "second"), ("both", "first")],
    ids=["second-lost", "both-lost-names-the-first"],
)
def test_the_forward_refusal_for_a_lost_right_names_the_first_person_who_lost_it(
    call, first, second, who_loses, named
):
    act(call, first, ACCEPTED)
    act(call, second, ACCEPTED)
    if who_loses == "both":
        first.groups.clear()
    second.groups.clear()

    forward_call(call.pk)

    entry = call.audit_entries.last()
    assert (entry.reason_code, entry.actor, entry.person.get_username()) == (
        NO_RIGHT_TO_DECIDE,
        None,
        named,
    )


def test_the_decision_entries_name_the_person_only_for_the_codes_of_the_right(tool):
    root = superuser("root")
    outsider = person("outsider")
    created = a_call_for_two_approvals(tool)
    act(created, root, ACCEPTED)
    with pytest.raises(DecisionRefused):
        act(created, root, ACCEPTED)
    with pytest.raises(DecisionRefused):
        act(created, outsider, ACCEPTED)

    named = {
        (entry.reason_code, entry.person.get_username())
        for entry in AuditEntry.objects.filter(person__isnull=False)
    }
    assert named == {
        (SUPERUSER_ONLY_DECISION, "root"),
        (NO_RIGHT_TO_DECIDE, "outsider"),
    }
    assert not AuditEntry.objects.filter(
        reason_code__in=[ALREADY_APPROVED, ALREADY_DECIDED, APPROVAL_RECORDED],
        person__isnull=False,
    ).exists()


def test_the_admin_shows_the_person_of_an_entry_in_the_list_and_on_the_call_page(
    admin_client, call
):
    named = person("carol-7f3a")
    AuditEntry.objects.create(
        call=call,
        new_status=CallStatus.PENDING,
        reason_code=NO_RIGHT_TO_DECIDE,
        person=named,
    )

    listing = admin_client.get(reverse("admin:reststroke_auditentry_changelist"))
    page = admin_client.get(reverse("admin:reststroke_call_change", args=[call.pk]))

    assert b"carol-7f3a" in listing.content
    assert b"carol-7f3a" in page.content
