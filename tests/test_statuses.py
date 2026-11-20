from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from reststroke.models import AgentRun, ProposedAction
from reststroke.statuses import (
    REQUEST_TRANSITIONS,
    RUN_TRANSITIONS,
    RequestStatus,
    RunStatus,
    TransitionNotAllowed,
)


@pytest.fixture
def run(db):
    requester = get_user_model().objects.create_user("requester")
    return AgentRun.objects.create(requester=requester, adapter="test")


def new_row(kind, run):
    if kind == "run":
        return AgentRun(requester=run.requester, adapter="test")
    return ProposedAction(
        run=run,
        turn=run.turn,
        tool_call_id="call-1",
        action="test",
        target_model=run.requester._meta.label,
        target_id=str(run.requester.pk),
        requester=run.requester,
        deadline=timezone.now() + timedelta(hours=1),
    )


@pytest.mark.parametrize(
    ("kind", "old", "new"),
    [
        # A new row starts in a status of the first step only.
        ("request", None, RequestStatus.EXECUTED),
        ("run", None, RunStatus.FINISHED),
        # No execution without an approval.
        ("request", RequestStatus.PENDING, RequestStatus.EXECUTED),
        # A final status does not change.
        ("request", RequestStatus.REJECTED, RequestStatus.APPROVED),
        ("run", RunStatus.FINISHED, RunStatus.RUNNING),
    ],
)
def test_a_status_change_that_is_not_allowed_is_refused(run, kind, old, new):
    row = new_row(kind, run)
    if old is not None:
        row.save()
        # QuerySet.update skips save(), so it sets the old status directly.
        type(row).objects.filter(pk=row.pk).update(status=old)
    row.status = new
    # A save that writes the status only is checked too.
    for kwargs in ({}, {"update_fields": ["status"]}):
        with pytest.raises(TransitionNotAllowed):
            row.save(**kwargs)
    if old is None:
        assert not type(row).objects.filter(status=new).exists()
    else:
        row.refresh_from_db()
        assert row.status == old


def test_exactly_the_final_statuses_allow_no_change():
    final_requests = {s for s in RequestStatus if not REQUEST_TRANSITIONS.get(s)}
    final_runs = {s for s in RunStatus if not RUN_TRANSITIONS.get(s)}
    assert final_requests == {
        RequestStatus.EXECUTED,
        RequestStatus.REJECTED,
        RequestStatus.EXPIRED,
        RequestStatus.REFUSED_AT_PROPOSAL,
        RequestStatus.REFUSED_AT_EXECUTION,
        RequestStatus.FAILED,
    }
    assert final_runs == {RunStatus.FINISHED, RunStatus.FAILED}


def test_a_request_and_its_run_make_the_allowed_changes(run):
    request = new_row("request", run)
    request.save()
    for status in (RequestStatus.APPROVED, RequestStatus.EXECUTED):
        request.status = status
        request.save()
    # A save that keeps the status, as when a service writes the result.
    request.result = {"done": True}
    request.save()
    # A turn that waits for a decision, then the resume, then the answer.
    for status in (
        RunStatus.RUNNING,
        RunStatus.WAITING_FOR_APPROVAL,
        RunStatus.QUEUED,
        RunStatus.RUNNING,
        RunStatus.FINISHED,
    ):
        run.status = status
        run.save()
    request.refresh_from_db()
    run.refresh_from_db()
    assert (request.status, run.status) == (RequestStatus.EXECUTED, RunStatus.FINISHED)


def test_a_stale_copy_is_checked_against_the_stored_status(run):
    request = new_row("request", run)
    request.save()
    stale = ProposedAction.objects.get(pk=request.pk)
    request.status = RequestStatus.REJECTED
    request.save()
    # The stale copy still reads "pending", but the stored status is final.
    stale.status = RequestStatus.APPROVED
    with pytest.raises(TransitionNotAllowed):
        stale.save()
    # A new instance with the primary key of the row is checked in the same
    # way: its default status, "pending", is refused.
    copy = new_row("request", run)
    copy.pk = request.pk
    with pytest.raises(TransitionNotAllowed):
        copy.save()
