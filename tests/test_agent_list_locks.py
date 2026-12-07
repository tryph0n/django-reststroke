"""A change of the list of an agent and an arrival at the same moment (#267)."""

import threading

import pytest
from agents import agent_key, make_agent
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection, connections, transaction
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from requesters import make_requester
from tools import reviewed_tool

from reststroke import agent_lists
from reststroke.calls.arrivals import receive_call
from reststroke.calls.forwards import forward_call
from reststroke.models import Agent, Call, Rule
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def tool():
    return reviewed_tool(
        server="docs", name="search", sends_data_out=False, arguments=OPEN
    )


def arrive(origin):
    return receive_call(
        agent_key=agent_key("assistant"),
        requester="requester",
        server="docs",
        tool="search",
        session_reference="s",
        origin_reference=origin,
    )


def run_together(monkeypatch, pause, change):
    """Run an arrival and ``change()`` at once; the arrival waits after its list read.

    The arrival stops after its second read of the list, inside its transaction,
    for ``pause`` seconds, and ``change()`` starts then. Return the call of the
    arrival and the errors of both threads.
    """
    second_read = threading.Event()
    read = Agent.may_act_for
    reads = []

    def pause_after_the_second_read(self, who):
        allowed = read(self, who)
        if threading.current_thread().name == "arrival":
            reads.append(allowed)
            if len(reads) == 2:
                second_read.set()
                threading.Event().wait(pause)
        return allowed

    monkeypatch.setattr(Agent, "may_act_for", pause_after_the_second_read)
    result = {}

    def guarded(name, function):
        try:
            if name == "change":
                assert second_read.wait(timeout=10)
            result[name] = function()
        except Exception as error:  # noqa: BLE001
            result[f"{name}-error"] = repr(error)[:200]
        finally:
            connections.close_all()

    threads = [
        threading.Thread(
            target=guarded, args=("arrival", lambda: arrive("o-2")), name="arrival"
        ),
        threading.Thread(target=guarded, args=("change", change), name="change"),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    return result


def list_through_the_group(agent, requester):
    group = Group.objects.create(name="listed")
    requester.groups.add(group)
    agent.requester_groups.set([group])
    agent.requesters.clear()
    return group


def leave_from_the_group(agent, requester, group):
    group.user_set.remove(requester)


def leave_as_person(agent, requester, group):
    agent.requesters.remove(requester)


def leave_the_group(agent, requester, group):
    requester.groups.remove(group)


def leave_with_a_clear(agent, requester, group):
    requester.groups.clear()


def group_is_deleted(agent, requester, group):
    group.delete()


@pytest.mark.parametrize(
    "leave",
    [
        leave_as_person,
        leave_the_group,
        leave_from_the_group,
        leave_with_a_clear,
        group_is_deleted,
    ],
    ids=["person", "leaves-group", "reverse", "leaves-with-clear", "group-deleted"],
)
def test_a_call_stored_while_the_requester_leaves_the_list_is_refused(
    tool, monkeypatch, leave
):
    agent = make_agent()
    requester = make_requester(tool)
    group = list_through_the_group(agent, requester)
    if leave is leave_as_person:
        agent.requesters.set([requester])
        agent.requester_groups.clear()

    def change():
        leave(
            Agent.objects.get(pk=agent.pk),
            get_user_model().objects.get(pk=requester.pk),
            group,
        )

    result = run_together(monkeypatch, 1, change)

    assert [key for key in result if key.endswith("error")] == []
    call = Call.objects.get(pk=result["arrival"].pk)
    assert call.status == CallStatus.REFUSED
    assert call.audit_entries.last().reason_code == "requester_left_list"
    assert not agent.may_act_for(requester)


def test_the_page_of_a_person_and_an_arrival_above_rights_do_not_deadlock(
    tool, monkeypatch
):
    agent = make_agent()
    requester = get_user_model().objects.create_user("requester")
    group = list_through_the_group(agent, requester)
    assert arrive("o-1").status == CallStatus.PENDING

    def user_page():
        with transaction.atomic():
            user = get_user_model().objects.get(pk=requester.pk)
            user.save()
            user.groups.remove(group)

    result = run_together(monkeypatch, 1.5, user_page)

    assert [key for key in result if key.endswith("error")] == []
    call = Call.objects.get(pk=result["arrival"].pk)
    assert call.rights_class == Call.RightsClass.ABOVE
    assert call.status == CallStatus.REFUSED


def test_a_call_outside_the_list_reads_no_right_and_locks_no_row_of_the_person(tool):
    agent = make_agent()
    make_requester(tool, "with-right")
    get_user_model().objects.create_user("without-right")
    inactive = make_requester(tool, "inactive")
    inactive.is_active = False
    inactive.save()
    agent.requesters.clear()
    queries = {}
    for name in ("with-right", "without-right", "inactive"):
        with CaptureQueriesContext(connection) as captured:
            call = receive_call(
                agent_key=agent_key("assistant"),
                requester=name,
                server="docs",
                tool="search",
                session_reference=name,
                origin_reference=name,
            )
        assert call.audit_entries.get().reason_code == "requester_not_allowed"
        queries[name] = [q["sql"] for q in captured]

    assert len({len(sql) for sql in queries.values()}) == 1
    for sql in queries.values():
        assert not any("callright" in q.lower() or "NO KEY UPDATE" in q for q in sql)


def test_a_call_accepted_while_a_group_joins_the_list_and_its_member_leaves_it(
    tool, monkeypatch
):
    """The removal from the group lists the agents before the group joins the list.

    So it finds no agent to refuse, and the arrival, which does not see the
    removal yet, stores an accepted call for a requester outside the list.
    """
    Rule.objects.create(tool=tool, effect=Rule.Effect.ACCEPT)
    agent = make_agent()
    requester = make_requester(tool)
    agent.requesters.clear()
    group = Group.objects.create(name="joins")
    requester.groups.add(group)
    listed = threading.Event()
    go_on = threading.Event()
    listing = agent_lists._listing

    def pause_after_the_listing(group_ids):
        found = listing(group_ids)
        if threading.current_thread().name == "change":
            listed.set()
            go_on.wait(timeout=10)
        return found

    monkeypatch.setattr(agent_lists, "_listing", pause_after_the_listing)
    errors = []

    def leave_the_group():
        try:
            with transaction.atomic():
                get_user_model().objects.get(pk=requester.pk).groups.remove(group)
        except Exception as error:  # noqa: BLE001
            errors.append(repr(error)[:200])
        finally:
            connections.close_all()

    change = threading.Thread(target=leave_the_group, name="change")
    change.start()
    assert listed.wait(timeout=10)
    agent.requester_groups.add(group)
    call = arrive("o-1")
    go_on.set()
    change.join(timeout=30)

    assert errors == []
    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED
    assert not agent.may_act_for(requester)
    call, passed = forward_call(str(call.pk))
    assert not passed
    assert call.status == CallStatus.REFUSED
    assert call.audit_entries.last().reason_code == "requester_left_list"


def read_the_list_while_the_page_of_the_agent_is_saved(admin_client, agent, reader):
    """Run ``reader()``, and save the page of the agent after its first read of the list.

    The save lists the requester as a person and removes the group through which
    the list named them, so each committed state of the list names them. The
    reader stops after its first statement on the persons of the list, and goes
    on after the save commits. Return what ``reader()`` returns.
    """
    first_read = threading.Event()
    go_on = threading.Event()
    result = {}

    def stop_after_the_first_read(execute, sql, params, many, context):
        output = execute(sql, params, many, context)
        if "reststroke_agent_requesters" in sql and not first_read.is_set():
            first_read.set()
            assert go_on.wait(timeout=10)
        return output

    def read():
        try:
            with connection.execute_wrapper(stop_after_the_first_read):
                result["value"] = reader()
        except Exception as error:  # noqa: BLE001
            result["error"] = repr(error)[:200]
        finally:
            connections.close_all()

    thread = threading.Thread(target=read, name="reader")
    thread.start()
    assert first_read.wait(timeout=10)
    requester = get_user_model().objects.get(username="requester")
    try:
        response = admin_client.post(
            reverse("admin:reststroke_agent_change", args=[agent.pk]),
            {"name": agent.name, "is_active": "on", "requesters": [requester.pk]},
        )
    finally:
        go_on.set()
    thread.join(timeout=30)
    assert not thread.is_alive()
    assert response.status_code == 302
    assert "error" not in result, result
    return result["value"]


@pytest.mark.parametrize("moment", ["arrival", "forward"])
def test_a_save_that_keeps_the_requester_in_the_list_refuses_no_read_of_the_list(
    tool, admin_client, moment
):
    Rule.objects.create(tool=tool, effect=Rule.Effect.ACCEPT)
    agent = make_agent()
    requester = make_requester(tool)
    list_through_the_group(agent, requester)
    if moment == "arrival":
        call, reached_tool = read_the_list_while_the_page_of_the_agent_is_saved(
            admin_client, agent, lambda: (arrive("o-1"), True)
        )
        assert call.status == CallStatus.ACCEPTED
    else:
        accepted = arrive("o-1")
        assert accepted.status == CallStatus.ACCEPTED
        call, reached_tool = read_the_list_while_the_page_of_the_agent_is_saved(
            admin_client, agent, lambda: forward_call(str(accepted.pk))
        )
        assert reached_tool

    reasons = [entry.reason_code for entry in call.audit_entries.all()]
    assert "requester_not_allowed" not in reasons
    assert "requester_left_list" not in reasons
    assert Agent.objects.get(pk=agent.pk).may_act_for(requester)


def test_the_forward_takes_no_lock_other_than_the_lock_of_the_call(tool):
    Rule.objects.create(tool=tool, effect=Rule.Effect.ACCEPT)
    agent = make_agent()
    requester = make_requester(tool)
    list_through_the_group(agent, requester)
    call = arrive("o-1")
    assert call.status == CallStatus.ACCEPTED

    with CaptureQueriesContext(connection) as captured:
        _, passed = forward_call(str(call.pk))

    assert passed
    locks = ("FOR UPDATE", "FOR NO KEY UPDATE", "FOR SHARE", "FOR KEY SHARE")
    locking = [q["sql"] for q in captured if any(lock in q["sql"] for lock in locks)]
    assert locking
    assert all('FROM "reststroke_call"' in sql and "JOIN" not in sql for sql in locking)
