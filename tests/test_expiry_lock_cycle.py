"""The scheduled passes and the save of a user page do not deadlock (#745).

The audit entry of a call checks its foreign key to the requester at the commit
(``FOR KEY SHARE`` on the person row), and a rename holds that row in
``FOR UPDATE``. A race test needs real commits and one connection for each thread.
"""

import threading
from datetime import date, timedelta

import pytest
from arrival_requests import arrived_call, change_field
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import transaction
from django.utils import timezone
from race_threads import a_connection_waits_for_a_lock, start_threads
from requesters import make_known
from tools import search_tool

from reststroke import signals
from reststroke.calls.expiries import expire_calls, refuse_ended_key_calls
from reststroke.models import Agent, Call
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db(transaction=True)

PASSES = [
    pytest.param(expire_calls, "deadline_passed", CallStatus.EXPIRED, id="expiry"),
    pytest.param(
        refuse_ended_key_calls, "agent_key_ended", CallStatus.REFUSED, id="ended-key"
    ),
]


@pytest.fixture
def listed_call():
    """Return a call that both passes may move and the person who made it.

    The agent lists the person through a group, so removing the person from the
    group refuses the open call (``requester_left_list``).
    """
    requester = make_known(search_tool())
    group = Group.objects.create(name="listed")
    requester.groups.add(group)
    agent = Agent.objects.get(name="assistant")
    agent.requester_groups.set([group])
    agent.requesters.clear()
    call = arrived_call()
    change_field(call, deadline=timezone.now() - timedelta(seconds=1))
    Agent.objects.filter(pk=agent.pk).update(key_end_date=date(2020, 1, 1))
    return call, requester, group


def rename_and_leave(requester, group, after_rename=lambda: None):
    """Save the person with a new login, then remove them from the group, in one transaction."""
    with transaction.atomic():
        user = get_user_model().objects.get(pk=requester.pk)
        user.login = "renamed"
        user.save()
        after_rename()
        user.groups.remove(group)


def check_the_save_is_stored(requester, group):
    user = get_user_model().objects.get(pk=requester.pk)
    assert user.login == "renamed"
    assert not user.groups.filter(pk=group.pk).exists()


@pytest.mark.parametrize(("run_pass", "code", "status"), PASSES)
def test_a_pass_that_holds_the_call_and_a_rename_that_waits_for_it_do_not_deadlock(
    listed_call, monkeypatch, run_pass, code, status
):
    call, requester, group = listed_call
    inside = threading.Event()
    go_on = threading.Event()
    original = signals.send_call_refused

    def hold_before_the_commit(held, held_code):
        original(held, held_code)
        if threading.current_thread() is not threading.main_thread():
            inside.set()
            go_on.wait(timeout=10)

    monkeypatch.setattr(signals, "send_call_refused", hold_before_the_commit)

    passing = start_threads(run_pass, names=["pass"])
    assert inside.wait(timeout=5)
    page = start_threads(lambda: rename_and_leave(requester, group), names=["page"])
    assert a_connection_waits_for_a_lock()
    go_on.set()
    (moved,) = passing.join()
    page.join()

    check_the_save_is_stored(requester, group)
    assert moved == 1
    call.refresh_from_db()
    assert call.status == status
    assert list(call.audit_entries.filter(new_status=status).values("reason_code")) == [
        {"reason_code": code}
    ]


@pytest.mark.parametrize("run_pass", [expire_calls, refuse_ended_key_calls])
def test_a_rename_that_waits_for_the_call_leaves_the_call_to_the_page_and_the_pass_does_not_wait(
    listed_call, run_pass
):
    call, requester, group = listed_call
    renamed = threading.Event()
    go_on = threading.Event()

    def page():
        rename_and_leave(
            requester,
            group,
            after_rename=lambda: (renamed.set(), go_on.wait(timeout=10)),
        )

    page_workers = start_threads(page, names=["page"])
    assert renamed.wait(timeout=5)
    passed = threading.Event()

    def the_pass():
        moved = run_pass()
        passed.set()
        return moved

    passing = start_threads(the_pass, names=["pass"])
    assert passed.wait(timeout=2)
    go_on.set()
    (moved,) = passing.join()
    page_workers.join()

    check_the_save_is_stored(requester, group)
    assert moved == 0
    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED
    assert list(
        call.audit_entries.filter(new_status=CallStatus.REFUSED).values("reason_code")
    ) == [{"reason_code": "requester_left_list"}]
    assert run_pass() == 0


@pytest.mark.parametrize(("run_pass", "code", "status"), PASSES)
def test_a_call_whose_requester_row_is_locked_keeps_its_status_until_the_row_is_free(
    listed_call, run_pass, code, status
):
    call, requester, _ = listed_call
    locked = threading.Event()
    go_on = threading.Event()

    def hold_the_row():
        with transaction.atomic():
            get_user_model().objects.select_for_update().get(pk=requester.pk)
            locked.set()
            go_on.wait(timeout=10)

    holder = start_threads(hold_the_row, names=["holder"])
    assert locked.wait(timeout=5)
    while_held = run_pass()
    status_while_held = Call.objects.get(pk=call.pk).status
    go_on.set()
    holder.join()

    assert (while_held, status_while_held) == (0, CallStatus.PENDING)
    assert run_pass() == 1
    call.refresh_from_db()
    assert call.status == status
    assert list(call.audit_entries.filter(new_status=status).values("reason_code")) == [
        {"reason_code": code}
    ]
