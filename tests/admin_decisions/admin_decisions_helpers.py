import itertools
import re

from agents import agent_key
from django.contrib.messages import get_messages
from django.test import Client
from django.urls import reverse
from gate_keys import gate_client

from reststroke.models import AuditEntry, Call

BODY = {
    "agent_key": agent_key("assistant"),
    "requester": "requester",
    "server": "docs",
    "tool": "search",
    "arguments": {"query": "arguments-7f3a"},
    "session_reference": "session-1",
}


REFUSED_MESSAGE = "L'appel est refusé."


origins = itertools.count(1)


def client_of(user):
    client = Client()
    client.force_login(user)
    return client


def arrive(known, **changes):
    response = gate_client().post(
        reverse("reststroke:arrival"),
        {**BODY, "origin_reference": f"origin-{next(origins)}", **changes},
        content_type="application/json",
    )
    assert response.status_code == 201
    assert response.json()["answer"] == "pending"
    return Call.objects.get(pk=response.json()["call"])


def page_messages(response):
    return [str(message) for message in get_messages(response.wsgi_request)]


def page_levels(response):
    return [message.level for message in get_messages(response.wsgi_request)]


def page_fingerprint(response):
    found = re.search(
        r'<input type="hidden" name="fingerprint" value="([0-9a-f]*)">',
        response.content.decode(),
    )
    assert found
    return found.group(1)


def accept_url(call):
    return reverse("admin:reststroke_call_accept", args=[call.pk])


def refuse_url(call):
    return reverse("admin:reststroke_call_refuse", args=[call.pk])


def change_url(call):
    return reverse("admin:reststroke_call_change", args=[call.pk])


def last_entry(call):
    return AuditEntry.objects.filter(call=call).last()


def set_entries(call, *entries):
    # The protected manager refuses the delete: clear the arrival entry through the base manager.
    AuditEntry._base_manager.filter(call=call).delete()
    for old_status, new_status, rule, code in entries:
        AuditEntry.objects.create(
            call=call,
            old_status=old_status,
            new_status=new_status,
            rule=rule,
            reason_code=code,
        )
