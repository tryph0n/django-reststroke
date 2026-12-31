"""The change pages of a tool and of an agent refuse a save from an old page."""

import threading
import uuid
from datetime import date
from types import SimpleNamespace

import pytest
from admin_pages import page_fingerprint, post_page
from agents import agent_key, make_agent
from django.contrib import admin, messages
from django.contrib.auth.models import Group
from django.db import connection, transaction
from django.db.models.signals import post_save
from django.forms import ModelForm
from django.urls import reverse
from race_threads import a_connection_waits_for_a_lock, start_threads
from tools import (
    client_of,
    person,
    reviewed_tool,
    staff,
    superuser,
    tool_form_data,
)

from reststroke.admin.base import PAGE_FINGERPRINT, _PageFingerprintForm
from reststroke.models import (
    Agent,
    AgentStateEntry,
    Tool,
    ToolApprovalsEntry,
    ToolMainArgumentEntry,
    ToolMarkEntry,
)
from reststroke.utils.keys import key_hash

pytestmark = pytest.mark.django_db(transaction=True)

REFUSAL_EN = (
    "This page is out of date: its values may have changed since you opened it. "
    "Nothing is saved. Copy your text, then open the page again."
)
REFUSAL_FR = (
    "Cette page n’est plus à jour\u00a0: ses valeurs ont peut-être changé depuis que "
    "vous l’avez ouverte. Rien n’est enregistré. Copiez votre texte, puis "
    "rouvrez la page."
)


@pytest.fixture(autouse=True)
def _english(settings):
    settings.LANGUAGE_CODE = "en"


@pytest.fixture
def tool():
    return reviewed_tool(server="docs", name="search", sends_data_out=False)


@pytest.fixture
def agent():
    return make_agent(purpose="Answers")


def tool_url(tool):
    return reverse("admin:reststroke_tool_change", args=[tool.pk])


def agent_url(agent):
    return reverse("admin:reststroke_agent_change", args=[agent.pk])


def tool_save(tool, **fields):
    """The form of the tool as its page shows it now, with ``fields`` changed."""
    tool.refresh_from_db()
    data = tool_form_data(
        arguments='{"q": {"type": "string"}}' if tool.arguments else "{}",
        approvals_needed=tool.approvals_needed,
        what_to_check=tool.what_to_check,
    )
    if tool.sends_data_out:
        data["sends_data_out"] = "on"
    return {**data, **fields}


def agent_save(agent, **fields):
    """The form of the agent as its page shows it now, with ``fields`` changed."""
    agent.refresh_from_db()
    data = {
        "name": agent.name,
        "purpose": agent.purpose,
        "contact": agent.contact_id or "",
        "key_end_date": agent.key_end_date or "",
        "requesters": list(agent.requesters.values_list("pk", flat=True)),
        "requester_groups": list(agent.requester_groups.values_list("pk", flat=True)),
    }
    if agent.is_active:
        data["is_active"] = "on"
    return {**data, **fields}


def stop(agent):
    Agent.objects.filter(pk=agent.pk).update(is_active=False)


def remove_a_requester(agent):
    agent.requesters.remove(agent.requesters.first())


def add_a_requester(agent):
    agent.requesters.add(person("added"))


def add_a_group(agent):
    agent.requester_groups.add(Group.objects.create(name="added"))


def set_the_end_date(agent):
    Agent.objects.filter(pk=agent.pk).update(key_end_date=date(2027, 1, 31))


AGENT_CHANGES = {
    "stop": stop,
    "requester removed": remove_a_requester,
    "requester added": add_a_requester,
    "group added": add_a_group,
    "end date set": set_the_end_date,
}


def stored_agent(agent):
    """Return the row of the agent and its two lists, as stored now."""
    return (
        Agent.objects.filter(pk=agent.pk).values().get(),
        set(agent.requesters.values_list("pk", flat=True)),
        set(agent.requester_groups.values_list("pk", flat=True)),
    )


TOOL_CHANGES = {
    "mark": {"sends_data_out": True},
    "approvals": {"approvals_needed": 3},
    "declaration": {"arguments": {"q": {"type": "string"}}},
}


@pytest.mark.parametrize("change", TOOL_CHANGES)
def test_a_save_from_a_page_opened_before_a_change_of_the_tool_stores_nothing(
    tool, change
):
    client = client_of(superuser("saver"))
    shown = page_fingerprint(client, tool_url(tool))
    Tool.objects.filter(pk=tool.pk).update(**TOOL_CHANGES[change])
    stored = Tool.objects.filter(pk=tool.pk).values().get()

    response = post_page(
        client,
        tool_url(tool),
        tool_save(tool, what_to_check="New text", approvals_needed=1),
        fingerprint=shown,
    )

    assert response.status_code == 200
    assert Tool.objects.filter(pk=tool.pk).values().get() == stored
    assert not ToolMarkEntry.objects.exists()
    assert not ToolApprovalsEntry.objects.exists()
    assert not ToolMainArgumentEntry.objects.exists()


@pytest.mark.parametrize("change", AGENT_CHANGES)
def test_a_save_from_a_page_opened_before_a_change_of_the_agent_stores_nothing(
    agent, change
):
    agent.requesters.set([person("first")])
    client = client_of(superuser("saver"))
    shown = page_fingerprint(client, agent_url(agent))
    before = stored_agent(agent)
    AGENT_CHANGES[change](agent)
    after = stored_agent(agent)
    assert after != before

    response = post_page(
        client,
        agent_url(agent),
        agent_save(agent, purpose="New text", is_active="on"),
        fingerprint=shown,
    )

    assert response.status_code == 200
    assert stored_agent(agent) == after
    assert not AgentStateEntry.objects.exists()


def test_a_save_after_a_new_key_keeps_the_new_key_and_refuses_the_old_one(agent):
    client = client_of(superuser("saver"))
    shown = page_fingerprint(client, agent_url(agent))
    agent.make_key()
    agent.refresh_from_db()
    new_hash = agent.key_hash

    response = post_page(
        client,
        agent_url(agent),
        agent_save(agent, purpose="New text"),
        fingerprint=shown,
    )

    assert response.status_code == 302
    agent.refresh_from_db()
    assert (agent.purpose, agent.key_hash) == ("New text", new_hash)
    assert not Agent.objects.filter(key_hash=key_hash(agent_key("assistant"))).exists()


@pytest.mark.parametrize(
    ("url", "save", "model"),
    [
        pytest.param(tool_url, tool_save, Tool, id="tool"),
        pytest.param(agent_url, agent_save, Agent, id="agent"),
    ],
)
def test_a_save_of_a_row_that_a_delete_removed_stores_nothing_and_says_it_is_gone(
    tool, agent, url, save, model
):
    row = {Tool: tool, Agent: agent}[model]
    client = client_of(superuser("saver"))
    shown = page_fingerprint(client, url(row))
    data = save(row)
    model.objects.filter(pk=row.pk).delete()

    response = post_page(client, url(row), data, fingerprint=shown, follow=True)

    assert not model.objects.exists()
    assert [m.level for m in response.context["messages"]] == [messages.WARNING]


def stale_page_of_a_writer(tool):
    """Return the client of a non-superuser and the fingerprint of an old page."""
    tool.approvals_needed = 2
    tool.save()
    client = client_of(staff("writer", right_on=tool))
    shown = page_fingerprint(client, tool_url(tool))
    Tool.objects.filter(pk=tool.pk).update(approvals_needed=3)
    return client, shown


def test_the_refusal_is_the_only_error_and_the_typed_text_stays(tool):
    client, shown = stale_page_of_a_writer(tool)

    response = post_page(
        client,
        tool_url(tool),
        tool_save(tool, approvals_needed=1, what_to_check="Typed words"),
        fingerprint=shown,
    )

    form = response.context["adminform"].form
    assert dict(form.errors) == {"__all__": [REFUSAL_EN]}
    assert "Typed words" in response.content.decode()


def test_the_refusal_is_shown_in_french(tool, settings):
    client, shown = stale_page_of_a_writer(tool)
    settings.LANGUAGE_CODE = "fr"

    response = post_page(
        client,
        tool_url(tool),
        tool_save(tool, what_to_check="Typed words"),
        fingerprint=shown,
    )

    assert REFUSAL_FR in response.content.decode()


def test_a_second_press_is_refused_again_and_the_page_opened_again_saves(tool):
    client = client_of(superuser("saver"))
    shown = page_fingerprint(client, tool_url(tool))
    Tool.objects.filter(pk=tool.pk).update(sends_data_out=True)
    data = tool_save(tool, what_to_check="Typed words")

    first = post_page(client, tool_url(tool), data, fingerprint=shown)
    resent = {
        **data,
        "page_fingerprint": first.context["adminform"].form["page_fingerprint"].value(),
    }
    second = client.post(tool_url(tool), resent)
    assert (first.status_code, second.status_code) == (200, 200)
    assert Tool.objects.get().what_to_check == ""

    third = post_page(client, tool_url(tool), data)

    assert third.status_code == 302
    assert Tool.objects.get().what_to_check == "Typed words"


@pytest.mark.parametrize("sent", [None, "0" * 64], ids=["absent", "wrong"])
@pytest.mark.parametrize(
    ("url", "save", "model", "field", "before"),
    [
        pytest.param(tool_url, tool_save, Tool, "what_to_check", "", id="tool"),
        pytest.param(agent_url, agent_save, Agent, "purpose", "Answers", id="agent"),
    ],
)
def test_a_save_with_no_fingerprint_or_a_wrong_one_is_refused(
    tool, agent, url, save, model, field, before, sent
):
    row = {Tool: tool, Agent: agent}[model]
    client = client_of(superuser("saver"))
    extra = {} if sent is None else {"page_fingerprint": sent}

    response = client.post(url(row), {**save(row, **{field: "Typed"}), **extra})

    assert response.status_code == 200
    assert getattr(model.objects.get(), field) == before


def test_a_save_that_commits_while_the_post_waits_for_the_lock_is_refused(tool):
    client = client_of(superuser("saver"))
    shown = page_fingerprint(client, tool_url(tool))
    data = tool_save(tool, what_to_check="Typed words")

    with transaction.atomic():
        Tool.objects.select_for_update().get(pk=tool.pk)
        saving = start_threads(
            lambda: post_page(client, tool_url(tool), data, fingerprint=shown),
            timeout=30,
        )
        assert a_connection_waits_for_a_lock()
        Tool.objects.filter(pk=tool.pk).update(sends_data_out=True)
    [response] = saving.join()

    assert response.status_code == 200
    stored = Tool.objects.get()
    assert (stored.sends_data_out, stored.what_to_check) == (True, "")


def test_two_saves_from_the_same_page_at_the_same_moment_store_one_of_them(tool):
    first_client = client_of(superuser("one"))
    second_client = client_of(superuser("two"))
    shown = page_fingerprint(first_client, tool_url(tool))
    data = tool_save(tool, approvals_needed=2)

    def save(client):
        return lambda: (
            post_page(client, tool_url(tool), data, fingerprint=shown).status_code
        )

    with transaction.atomic():
        Tool.objects.select_for_update().get(pk=tool.pk)
        saving = start_threads(save(first_client), save(second_client), timeout=30)
        assert a_connection_waits_for_a_lock(connections_waiting=2)
    results = saving.join()

    assert sorted(results) == [200, 302]
    assert ToolApprovalsEntry.objects.count() == 1


def test_a_save_of_a_tool_whose_error_comes_from_the_host_is_not_shown_as_missing(tool):
    def broken(sender, **kwargs):
        raise ValueError("error of the host")

    client = client_of(superuser("saver"))
    post_save.connect(broken, sender=Tool)
    try:
        with pytest.raises(ValueError, match="error of the host"):
            post_page(client, tool_url(tool), tool_save(tool, what_to_check="Text"))
    finally:
        post_save.disconnect(broken, sender=Tool)


def test_the_fingerprint_of_a_list_of_items_with_a_uuid_key_is_a_digest():
    class Form(_PageFingerprintForm, ModelForm):
        class Meta:
            model = Agent
            fields = ("requesters",)

    items = [SimpleNamespace(pk=uuid.UUID(int=2)), SimpleNamespace(pk=uuid.UUID(int=1))]

    form = Form(initial={"requesters": items})

    assert len(form.initial[PAGE_FINGERPRINT]) == 64


def test_a_host_tool_page_with_its_own_fieldsets_still_saves(tool, monkeypatch):
    host = admin.site._registry[Tool]
    monkeypatch.setattr(
        host,
        "get_fieldsets",
        lambda request, obj=None: [(None, {"fields": ["what_to_check"]})],
    )
    client = client_of(superuser("saver"))

    response = post_page(client, tool_url(tool), tool_save(tool, what_to_check="Text"))

    assert response.status_code == 302
    assert Tool.objects.get().what_to_check == "Text"


@pytest.mark.parametrize("change", AGENT_CHANGES)
def test_a_change_of_the_agent_that_commits_while_the_post_waits_is_refused(
    agent, change
):
    agent.requesters.set([person("first")])
    client = client_of(superuser("saver"))
    shown = page_fingerprint(client, agent_url(agent))
    data = agent_save(agent, purpose="New text")

    with transaction.atomic():
        Agent.objects.select_for_update().get(pk=agent.pk)
        saving = start_threads(
            lambda: post_page(client, agent_url(agent), data, fingerprint=shown),
            timeout=30,
        )
        assert a_connection_waits_for_a_lock()
        AGENT_CHANGES[change](agent)
    [response] = saving.join()

    assert response.status_code == 200
    assert Agent.objects.get().purpose == "Answers"
    assert not AgentStateEntry.objects.exists()


def test_a_new_key_made_while_the_post_waits_stays_the_key(agent):
    client = client_of(superuser("saver"))
    shown = page_fingerprint(client, agent_url(agent))
    data = agent_save(agent, purpose="New text")

    with transaction.atomic():
        Agent.objects.select_for_update().get(pk=agent.pk)
        saving = start_threads(
            lambda: post_page(client, agent_url(agent), data, fingerprint=shown),
            timeout=30,
        )
        assert a_connection_waits_for_a_lock()
        agent.make_key()
    [response] = saving.join()

    agent.refresh_from_db()
    assert response.status_code == 302
    assert agent.purpose == "New text"
    assert not Agent.objects.filter(key_hash=key_hash(agent_key("assistant"))).exists()


def test_a_requester_that_code_adds_after_the_check_of_the_page_stays(agent):
    added = person("added")
    client = client_of(superuser("saver"))
    shown = page_fingerprint(client, agent_url(agent))
    data = agent_save(agent, purpose="New text")
    locked, go_on = threading.Event(), threading.Event()

    def pause_after_the_first_lock(execute, sql, params, many, context):
        result = execute(sql, params, many, context)
        if " FOR " in sql and not locked.is_set():
            locked.set()
            assert go_on.wait(timeout=10)
        return result

    def save():
        with connection.execute_wrapper(pause_after_the_first_lock):
            return post_page(client, agent_url(agent), data, fingerprint=shown)

    saving = start_threads(save, timeout=30)
    assert locked.wait(timeout=10)
    adding = start_threads(lambda: agent.requesters.add(added), timeout=30)
    a_connection_waits_for_a_lock()
    go_on.set()
    [response] = saving.join()
    adding.join()

    assert response.status_code == 302
    assert agent.requesters.filter(pk=added.pk).exists()
