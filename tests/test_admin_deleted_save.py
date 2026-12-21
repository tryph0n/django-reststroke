import threading

import pytest
from agents import make_agent
from django.contrib import messages
from django.contrib.auth.models import Group
from django.db import connection, transaction
from django.test import Client
from django.urls import reverse
from race_threads import a_connection_waits_for_a_lock, start_threads
from tools import person

from reststroke.models import (
    AgentToolRight,
    CallRight,
    DecisionRight,
    DecisionRightEntry,
    OwnCallRight,
    RuleRight,
    TeamManager,
    TeamManagerEntry,
    Tool,
)

pytestmark = pytest.mark.django_db(transaction=True)


def tool_and_group_right(model, **form_extra):
    def make():
        tool = Tool.objects.create(server="docs", name="search")
        group = Group.objects.create(name="first")
        right = model.objects.create(tool=tool, group=group)
        return right, {"tool": tool.pk, "group": group.pk, **form_extra}

    return make


def agent_right():
    tool = Tool.objects.create(server="docs", name="search")
    agent = make_agent()
    right = AgentToolRight.objects.create(agent=agent, tool=tool)
    return right, {"agent": agent.pk, "tool": tool.pk}


def team_manager():
    group = Group.objects.create(name="first")
    naming = TeamManager.objects.create(person=person("boss"), group=group)
    return naming, {"group": group.pk, "person": naming.person_id}


PAGES = [
    pytest.param(CallRight, tool_and_group_right(CallRight), id="call_right"),
    pytest.param(RuleRight, tool_and_group_right(RuleRight), id="rule_right"),
    pytest.param(AgentToolRight, agent_right, id="agent_tool_right"),
    pytest.param(
        DecisionRight,
        tool_and_group_right(DecisionRight, level=0),
        id="decision_right",
    ),
    pytest.param(OwnCallRight, tool_and_group_right(OwnCallRight), id="own_call_right"),
    pytest.param(TeamManager, team_manager, id="team_manager"),
]


def change_url(model, pk):
    return reverse(f"admin:reststroke_{model._meta.model_name}_change", args=[pk])


def levels(response):
    return [message.level for message in response.context["messages"]]


def records():
    return DecisionRightEntry.objects.count() + TeamManagerEntry.objects.count()


@pytest.mark.parametrize(("model", "make"), PAGES)
def test_a_save_that_waits_for_a_delete_of_its_row_stores_nothing_and_warns(
    admin_user, model, make
):
    row, data = make()
    client = Client()
    client.force_login(admin_user)

    def save_page():
        return client.post(change_url(model, row.pk), data, follow=True)

    with transaction.atomic():
        model.objects.select_for_update().get(pk=row.pk)
        saving = start_threads(save_page, timeout=30)
        assert a_connection_waits_for_a_lock()
        model.objects.filter(pk=row.pk).delete()
        records_after_delete = records()
    [response] = saving.join()

    assert not model.objects.filter(pk=row.pk).exists()
    assert levels(response) == [messages.WARNING]
    assert response.redirect_chain[0][0] == reverse("admin:index")
    assert records() == records_after_delete


@pytest.mark.parametrize(("model", "make"), PAGES)
def test_a_delete_that_starts_after_the_save_locked_its_row_waits_then_removes_it(
    admin_user, model, make
):
    row, data = make()
    client = Client()
    client.force_login(admin_user)
    locked = threading.Event()
    go_on = threading.Event()

    def stop_after_the_lock(execute, sql, params, many, context):
        output = execute(sql, params, many, context)
        if "FOR NO KEY UPDATE" in sql and not locked.is_set():
            locked.set()
            assert go_on.wait(timeout=10)
        return output

    def save_page():
        with connection.execute_wrapper(stop_after_the_lock):
            return client.post(change_url(model, row.pk), data, follow=True)

    saving = start_threads(save_page, timeout=30, names=("page",))
    assert locked.wait(timeout=10)
    deleting = start_threads(
        lambda: model.objects.filter(pk=row.pk).delete(), timeout=30
    )
    try:
        assert a_connection_waits_for_a_lock()
    finally:
        go_on.set()
    [response] = saving.join()
    deleting.join()

    assert levels(response) == [messages.SUCCESS]
    assert not model.objects.filter(pk=row.pk).exists()
