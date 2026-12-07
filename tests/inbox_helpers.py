import itertools

from agents import agent_key
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client
from django.urls import reverse
from gate_keys import gate_client

from reststroke.models import Call, DecisionRight

BODY = {
    "agent_key": agent_key("assistant"),
    "requester": "requester",
    "server": "docs",
    "tool": "search",
    "arguments": {"query": "arguments-7f3a"},
    "session_reference": "session-1",
}
origins = itertools.count(1)


def person(name, tool=None):
    """Create a user, with the right to decide the calls to ``tool`` if given."""
    user = get_user_model().objects.create_user(name)
    if tool is not None:
        group = Group.objects.create(name=f"{name}-group")
        DecisionRight.objects.create(tool=tool, group=group)
        user.groups.add(group)
    return user


def client_of(user, **options):
    client = Client(**options)
    client.force_login(user)
    return client


def arrive(known, answer="pending", **changes):
    response = gate_client().post(
        reverse("reststroke:arrival"),
        {**BODY, "origin_reference": f"origin-{next(origins)}", **changes},
        content_type="application/json",
    )
    assert response.status_code == 201
    assert response.json()["answer"] == answer
    return Call.objects.get(pk=response.json()["call"])


def url(name, call):
    return reverse(f"reststroke_inbox:{name}", args=[call.pk])
