from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from reststroke.models import Agent, AgentSession, Call
from reststroke.statuses import CALL_TRANSITIONS, CallStatus, TransitionNotAllowed


@pytest.fixture
def requester(db):
    return get_user_model().objects.create_user("requester")


def new_call(requester):
    agent = Agent.objects.get_or_create(name="agent")[0]
    session = AgentSession.objects.get_or_create(agent=agent, reference="session-1")[0]
    return Call(
        agent=agent,
        requester=requester,
        tool_name="search",
        server_name="docs",
        session=session,
        origin_reference="origin-1",
        deadline=timezone.now() + timedelta(hours=1),
    )


@pytest.mark.parametrize(
    ("old", "new"),
    [
        # A new call starts in a status of the first step only.
        (None, CallStatus.FORWARDED),
        (None, CallStatus.EXPIRED),
        # No forwarding without an acceptance.
        (CallStatus.PENDING, CallStatus.FORWARDED),
        # A final status does not change.
        (CallStatus.REFUSED, CallStatus.ACCEPTED),
        (CallStatus.EXPIRED, CallStatus.ACCEPTED),
        (CallStatus.FORWARDED, CallStatus.PENDING),
    ],
)
def test_a_status_change_that_is_not_allowed_is_refused(requester, old, new):
    call = new_call(requester)
    if old is not None:
        call.save()
        # QuerySet.update skips save(), so it sets the old status directly.
        Call.objects.filter(pk=call.pk).update(status=old)
    call.status = new
    # A save that writes the status only is checked too.
    for kwargs in ({}, {"update_fields": ["status"]}):
        with pytest.raises(TransitionNotAllowed):
            call.save(**kwargs)
    if old is None:
        assert not Call.objects.filter(status=new).exists()
    else:
        call.refresh_from_db()
        assert call.status == old


def test_exactly_the_final_statuses_allow_no_change():
    final = {s for s in CallStatus if not CALL_TRANSITIONS.get(s)}
    assert final == {CallStatus.FORWARDED, CallStatus.REFUSED, CallStatus.EXPIRED}


@pytest.mark.parametrize(
    "path",
    [
        (CallStatus.PENDING, CallStatus.ACCEPTED, CallStatus.FORWARDED),
        (
            CallStatus.PENDING,
            CallStatus.ACCEPTED,
            CallStatus.PENDING,
            CallStatus.ACCEPTED,
        ),
    ],
)
def test_a_call_makes_the_allowed_changes(requester, path):
    call = new_call(requester)
    for status in path:
        call.status = status
        call.save()
    # A save that keeps the status, as when a service writes another field.
    call.justification = "reason"
    call.save()
    call.refresh_from_db()
    assert call.status == path[-1]


def test_a_stale_copy_is_checked_against_the_stored_status(requester):
    call = new_call(requester)
    call.save()
    stale = Call.objects.get(pk=call.pk)
    call.status = CallStatus.REFUSED
    call.save()
    # The stale copy still reads "pending", but the stored status is final.
    stale.status = CallStatus.ACCEPTED
    with pytest.raises(TransitionNotAllowed):
        stale.save()
    # A new instance with the primary key of the row is checked in the same
    # way: its default status, "pending", is refused.
    copy = new_call(requester)
    copy.pk = call.pk
    with pytest.raises(TransitionNotAllowed):
        copy.save()
