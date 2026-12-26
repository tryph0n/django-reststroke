"""A save of an agent that a delete removed stores nothing."""

import threading

import pytest
from admin_pages import post_page
from agents import agent_key, make_agent
from arrival_requests import post_arrival
from django.contrib import messages
from django.db import connection, transaction
from django.test import Client
from django.urls import reverse
from race_threads import a_connection_waits_for_a_lock, start_threads
from tools import search_tool

from reststroke.models import Agent
from reststroke.utils.keys import key_hash

pytestmark = pytest.mark.django_db(transaction=True)


def page_post(agent, client):
    """Save the page with the lists as they are, so the save changes no list."""
    url = reverse("admin:reststroke_agent_change", args=[agent.pk])
    data = {
        "name": agent.name,
        "purpose": "docs",
        "contact": "",
        "is_active": "on",
        "requesters": list(agent.requesters.values_list("pk", flat=True)),
    }
    return post_page(client, url, data, follow=True)


def check_the_agent_is_gone(pk):
    assert not Agent.objects.filter(pk=pk).exists()
    assert not Agent.objects.filter(key_hash=key_hash(agent_key("assistant"))).exists()


def test_a_save_that_waits_for_a_delete_of_the_agent_stores_nothing_and_warns(
    admin_user,
):
    agent = make_agent()
    pk = agent.pk
    client = Client()
    client.force_login(admin_user)

    with transaction.atomic():
        Agent.objects.select_for_update().get(pk=agent.pk)
        saving = start_threads(lambda: page_post(agent, client), timeout=30)
        assert a_connection_waits_for_a_lock()
        agent.delete()
    [response] = saving.join()

    check_the_agent_is_gone(pk)
    assert [m.level for m in response.context["messages"]] == [messages.WARNING]
    assert response.redirect_chain[0][0] == reverse("admin:index")
    search_tool()
    refused = post_arrival()
    assert (refused.status_code, refused.json()) == (403, {"error": "unknown_agent"})


def test_a_delete_that_starts_after_the_save_locked_the_agent_waits_then_removes_it(
    admin_user,
):
    agent = make_agent()
    pk = agent.pk
    client = Client()
    client.force_login(admin_user)
    locked = threading.Event()
    go_on = threading.Event()

    def stop_after_the_lock(execute, sql, params, many, context):
        output = execute(sql, params, many, context)
        if "FOR UPDATE" in sql and not locked.is_set():
            locked.set()
            assert go_on.wait(timeout=10)
        return output

    def save_page():
        with connection.execute_wrapper(stop_after_the_lock):
            return page_post(agent, client)

    saving = start_threads(save_page, timeout=30, names=("page",))
    assert locked.wait(timeout=10)
    deleting = start_threads(agent.delete, timeout=30)
    try:
        assert a_connection_waits_for_a_lock()
    finally:
        go_on.set()
    [response] = saving.join()
    deleting.join()

    check_the_agent_is_gone(pk)
    assert [m.level for m in response.context["messages"]] == [messages.SUCCESS]


def test_a_full_save_of_a_loaded_agent_whose_row_was_deleted_raises_and_stores_nothing():
    agent = make_agent()
    loaded = Agent.objects.get(pk=agent.pk)
    Agent.objects.filter(pk=agent.pk).delete()

    with pytest.raises(Agent.DoesNotExist):
        loaded.save()

    check_the_agent_is_gone(agent.pk)
