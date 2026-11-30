"""The key of an agent: made in the admin, shown once, kept as a hash (#190)."""

import json
import logging
import re
import sys

import pytest
from agents import agent_key, make_agent
from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.signals import got_request_exception
from django.test import Client
from django.urls import reverse
from django.views.debug import ExceptionReporter

from reststroke import admin as reststroke_admin
from reststroke import models
from reststroke.models import (
    Agent,
    AgentSession,
    AuditEntry,
    Call,
    Decision,
)
from reststroke.utils.keys import key_hash, make_key

pytestmark = pytest.mark.django_db

KEY = agent_key("assistant")
SHOWN_KEY = re.compile(r"<code>([A-Za-z0-9_-]{43})</code>")


@pytest.fixture
def admin_client():
    user = get_user_model().objects.create_superuser("admin")
    client = Client()
    client.force_login(user)
    return client


def stored():
    return [
        list(model.objects.order_by("pk").values())
        for model in (Agent, Call, AuditEntry, Decision, AgentSession, LogEntry)
    ]


def new_key(client, agent):
    page = client.post(reverse("admin:reststroke_agent_key", args=[agent.pk]))
    assert page.status_code == 200
    return page, SHOWN_KEY.search(page.content.decode()).group(1)


def test_an_administrator_adds_disables_and_enables_an_agent_again(admin_client):
    add_url = reverse("admin:reststroke_agent_add")
    admin_client.post(add_url, {"name": "helper", "is_active": "on"})
    agent = Agent.objects.get(name="helper")
    assert agent.key_hash == ""
    change_url = reverse("admin:reststroke_agent_change", args=[agent.pk])
    key_url = reverse("admin:reststroke_agent_key", args=[agent.pk])
    assert f'href="{key_url}"' in admin_client.get(change_url).content.decode()
    new_key(admin_client, agent)
    enabled = list(Agent.objects.values())

    admin_client.post(change_url, {"name": "helper"})
    disabled = Agent.objects.get().is_active
    admin_client.post(change_url, {"name": "helper", "is_active": "on"})

    assert disabled is False
    assert list(Agent.objects.values()) == enabled


def test_a_new_key_is_shown_once_and_only_its_hash_is_kept(admin_client, caplog):
    caplog.set_level(logging.DEBUG)
    agent = make_agent()
    key_url = reverse("admin:reststroke_agent_key", args=[agent.pk])
    confirm = admin_client.get(key_url)
    assert not SHOWN_KEY.search(confirm.content.decode())
    assert Agent.objects.get().key_hash == key_hash(KEY)

    page, key = new_key(admin_client, agent)
    assert "no-store" in page.headers["Cache-Control"]
    assert Agent.objects.get().key_hash == key_hash(key)

    later_pages = [
        admin_client.get(url).content.decode()
        for url in (
            key_url,
            reverse("admin:reststroke_agent_change", args=[agent.pk]),
            reverse("admin:reststroke_agent_changelist"),
            reverse("admin:reststroke_agent_history", args=[agent.pk]),
        )
    ]
    assert all(key not in text for text in later_pages)
    assert key not in str(stored())
    assert key not in caplog.text
    assert json.loads(LogEntry.objects.get().change_message) == [
        {"changed": {"fields": ["key"]}}
    ]

    _, second = new_key(admin_client, agent)
    assert second != key
    assert Agent.objects.get().key_hash == key_hash(second)


@pytest.mark.parametrize(
    ("codename", "status"), [("view_agent", 403), ("change_agent", 200)]
)
def test_making_a_key_needs_the_change_permission(codename, status):
    agent = make_agent()
    user = get_user_model().objects.create_user("staff", is_staff=True)
    user.user_permissions.add(Permission.objects.get(codename=codename))
    client = Client()
    client.force_login(user)

    response = client.post(reverse("admin:reststroke_agent_key", args=[agent.pk]))

    assert response.status_code == status
    assert (Agent.objects.get().key_hash == key_hash(KEY)) == (status == 403)


def fail(*args, **kwargs):
    raise RuntimeError("failure-7f3a")


def fail_in_the_key_page(monkeypatch, admin_client, agent):
    made = make_key()
    monkeypatch.setattr(models, "make_key", lambda: made)
    monkeypatch.setattr(reststroke_admin, "render", fail)
    url = reverse("admin:reststroke_agent_key", args=[agent.pk])
    return made, lambda: admin_client.post(url)


@pytest.mark.parametrize("failure", [fail_in_the_key_page])
def test_an_error_report_holds_no_agent_key(admin_client, monkeypatch, failure):
    key, send = failure(monkeypatch, admin_client, make_agent())
    reports = []

    def report(sender, request, **kwargs):
        reports.append(ExceptionReporter(request, *sys.exc_info()).get_traceback_html())

    got_request_exception.connect(report)
    try:
        with pytest.raises(RuntimeError, match="failure-7f3a"):
            send()
    finally:
        got_request_exception.disconnect(report)

    # The failure comes after the view has the key, which is not in the report.
    [text] = reports
    assert "failure-7f3a" in text
    assert key not in text
    # The agent has the hash of this key: a key page that fails after it made
    # the key keeps the new hash, so the old key stops.
    assert Agent.objects.get().key_hash == key_hash(key)
