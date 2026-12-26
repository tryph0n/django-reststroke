"""The records of the stops and restarts of an agent."""

import pytest
from admin_pages import post_page
from agents import make_agent
from arrival_requests import arrived_call
from django.db import DatabaseError, transaction
from django.test import Client
from django.urls import reverse
from race_threads import a_connection_waits_for_a_lock, start_threads
from requesters import make_requester
from tools import search_tool, superuser

from reststroke.agent_entries import save_agent
from reststroke.models import Agent, AgentStateEntry, AgentToolRight, AuditEntry
from reststroke.statuses import CallStatus
from reststroke.utils.codes import AGENT_DISABLED

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def admin_user():
    return superuser("admin")


@pytest.fixture
def admin_client(admin_user):
    client = Client()
    client.force_login(admin_user)
    return client


@pytest.fixture
def waiting():
    """An agent with a requester, and a call of the agent that waits."""
    tool = search_tool()
    agent = make_agent(purpose="Answers invoices")
    agent.requesters.add(make_requester(tool))
    AgentToolRight.objects.create(agent=agent, tool=tool)
    return agent, arrived_call()


def save_form(client, agent, **changes):
    form = {
        "name": agent.name,
        "purpose": agent.purpose,
        "is_active": "on",
        "requesters": list(agent.requesters.values_list("pk", flat=True)),
        **changes,
    }
    form = {key: value for key, value in form.items() if value is not None}
    return post_page(
        client, reverse("admin:reststroke_agent_change", args=[agent.pk]), form
    )


def entries():
    return [
        (e.agent_name, e.is_active, e.actor_id) for e in AgentStateEntry.objects.all()
    ]


def test_clearing_and_checking_active_writes_one_record_each(
    admin_client, admin_user, waiting
):
    agent, call = waiting

    save_form(admin_client, agent, is_active=None)

    assert entries() == [("assistant", False, admin_user.pk)]
    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED

    save_form(admin_client, agent)

    assert entries() == [
        ("assistant", False, admin_user.pk),
        ("assistant", True, admin_user.pk),
    ]


@pytest.mark.parametrize("kept", ["name", "purpose", "requesters", "added"])
def test_a_save_that_keeps_the_flag_and_an_addition_write_no_record(
    admin_client, waiting, kept
):
    agent, _ = waiting
    if kept == "added":
        admin_client.post(
            reverse("admin:reststroke_agent_add"),
            {"name": "helper", "purpose": "Answers invoices", "is_active": "on"},
        )
        assert Agent.objects.filter(name="helper").exists()
    else:
        changes = {
            kept: {"name": "renamed", "purpose": "Other", "requesters": []}[kept]
        }
        assert save_form(admin_client, agent, **changes).status_code == 302

    assert not AgentStateEntry.objects.exists()


def test_two_saves_that_stop_the_same_agent_write_one_record_and_refuse_the_call_once(
    admin_user, waiting
):
    agent, call = waiting

    def stop():
        stopped = Agent.objects.get(pk=agent.pk)
        stopped.is_active = False
        save_agent(stopped, admin_user)

    with transaction.atomic():
        Agent.objects.select_for_update().get(pk=agent.pk)
        workers = start_threads(stop, stop)
        assert a_connection_waits_for_a_lock(connections_waiting=2)
    workers.join()

    assert entries() == [("assistant", False, admin_user.pk)]
    assert list(
        AuditEntry.objects.filter(call=call)
        .exclude(reason_code="")
        .values_list("reason_code", flat=True)
    ) == [AGENT_DISABLED]


def test_an_error_while_writing_the_record_leaves_the_agent_active_and_its_calls_open(
    admin_client, waiting, monkeypatch
):
    agent, call = waiting

    def fail(**fields):
        raise DatabaseError("record refused")

    monkeypatch.setattr(AgentStateEntry.objects, "create", fail)
    with pytest.raises(DatabaseError):
        save_form(admin_client, agent, is_active=None)

    agent.refresh_from_db()
    call.refresh_from_db()
    assert agent.is_active
    assert call.status == CallStatus.PENDING


def test_an_agent_with_a_record_can_be_deleted_and_its_records_keep_its_name(
    admin_client, admin_user
):
    agent = make_agent(purpose="Answers invoices")
    save_form(admin_client, agent, is_active=None)

    agent.delete()

    [entry] = AgentStateEntry.objects.all()
    assert (entry.agent, entry.agent_name, entry.actor) == (
        None,
        "assistant",
        admin_user,
    )
