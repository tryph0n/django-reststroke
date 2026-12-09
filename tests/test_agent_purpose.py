"""An agent has a purpose and an optional contact group, both for display (#443)."""

import pytest
from agents import make_agent
from arrival_requests import arrived_call
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client
from django.urls import reverse
from requesters import make_requester
from tools import search_tool

from reststroke.models import Agent, AgentToolRight
from reststroke.rights import can_decide
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin_client():
    user = get_user_model().objects.create_superuser("admin")
    client = Client()
    client.force_login(user)
    return client


@pytest.fixture
def waiting():
    """The agent, its contact group, and a call of the agent that waits."""
    tool = search_tool()
    requester = make_requester(tool)
    agent = make_agent()
    agent.requesters.add(requester)
    AgentToolRight.objects.create(agent=agent, tool=tool)
    return agent, tool, arrived_call()


def test_the_add_form_requires_a_purpose_and_needs_no_contact(admin_client):
    url = reverse("admin:reststroke_agent_add")

    refused = admin_client.post(url, {"name": "helper", "is_active": "on"})
    saved = admin_client.post(
        url, {"name": "helper", "is_active": "on", "purpose": "Answers invoices"}
    )

    assert refused.status_code == 200
    assert "purpose" in refused.context["adminform"].form.errors
    assert saved.status_code == 302
    agent = Agent.objects.get()
    assert (agent.purpose, agent.contact) == ("Answers invoices", None)


def test_a_member_of_the_contact_group_gets_no_right(waiting):
    agent, tool, _ = waiting
    group = Group.objects.create(name="team")
    member = get_user_model().objects.create_user("member")
    member.groups.add(group)
    agent.requesters.clear()

    agent.contact = group
    agent.save()

    assert not can_decide(member, tool)
    assert not agent.may_act_for(member)


def test_a_deleted_contact_group_leaves_the_agent_and_its_open_calls(waiting):
    agent, _, call = waiting
    group = Group.objects.create(name="team")
    agent.contact = group
    agent.save()

    group.delete()

    agent.refresh_from_db()
    call.refresh_from_db()
    assert agent.contact is None
    assert call.status == CallStatus.PENDING


def test_a_change_of_the_purpose_or_the_contact_leaves_the_open_calls(
    waiting, admin_client
):
    agent, _, call = waiting
    group = Group.objects.create(name="team")
    url = reverse("admin:reststroke_agent_change", args=[agent.pk])
    requesters = list(agent.requesters.values_list("pk", flat=True))
    form = {"name": agent.name, "is_active": "on", "requesters": requesters}

    admin_client.post(url, {**form, "purpose": "New text", "contact": group.pk})
    admin_client.post(url, {**form, "purpose": "Other text", "contact": ""})

    agent.refresh_from_db()
    call.refresh_from_db()
    assert (agent.purpose, agent.contact) == ("Other text", None)
    assert call.status == CallStatus.PENDING


def test_the_change_form_disables_an_agent_that_has_no_purpose(admin_client):
    agent = make_agent()
    url = reverse("admin:reststroke_agent_change", args=[agent.pk])

    response = admin_client.post(url, {"name": agent.name})

    assert response.status_code == 302
    agent.refresh_from_db()
    assert (agent.is_active, agent.purpose) == (False, "")
