"""Helpers for the tests that send requests of the gate: arrivals, answers, forwards."""

import itertools

from agents import agent_key
from django.urls import reverse
from gate_keys import gate_client

from reststroke.models import Call

origins = itertools.count(1)


def arrival_body(**changes):
    """Return the body of an arrival request, with ``changes`` to its fields."""
    return {
        "agent_key": agent_key("assistant"),
        "requester": "requester",
        "server": "docs",
        "tool": "search",
        "arguments": {"query": "arguments-7f3a"},
        "session_reference": "session-1",
        "origin_reference": "origin-1",
        **changes,
    }


def post_body(body, client=None):
    """Post ``body`` to the arrival route and return the response."""
    return (client or gate_client()).post(
        reverse("reststroke:arrival"), body, content_type="application/json"
    )


def post_arrival(client=None, **changes):
    """Post an arrival with the fields ``changes`` and return the response."""
    return post_body(arrival_body(**changes), client)


def arrival_answer(client=None, **changes):
    """Post an arrival, check that it is stored (201), and return its answer."""
    response = post_arrival(client, **changes)
    assert response.status_code == 201
    return response.json()


def arrived_call(answer="pending", **changes):
    """Post an arrival with a new origin, check its answer, and return its call."""
    changes = {"origin_reference": f"origin-{next(origins)}", **changes}
    body = arrival_answer(**changes)
    assert body["answer"] == answer
    return Call.objects.get(pk=body["call"])


def get_answer(call_id, client=None):
    """Return the response of the route that a gate reads the answer from."""
    return (client or gate_client()).get(reverse("reststroke:answer", args=[call_id]))


def post_forward(call_id, client=None):
    """Post the forward of the call ``call_id`` and return the response."""
    return (client or gate_client()).post(
        reverse("reststroke:forward", args=[call_id]),
        {},
        content_type="application/json",
    )


def change_arguments(call, arguments=None):
    """Change the arguments of a stored call, keep its stored fingerprint.

    Returns the call as stored.
    """
    arguments = {"query": "changed-7f3a"} if arguments is None else arguments
    Call.objects.filter(pk=call.pk).update(arguments=arguments)
    return Call.objects.get(pk=call.pk)


def change_field(call, **fields):
    """Change fields of a stored call, then store its new fingerprint.

    ``call`` is read again, so it holds the stored values.
    """
    Call.objects.filter(pk=call.pk).update(**fields)
    call.refresh_from_db()
    Call.objects.filter(pk=call.pk).update(fingerprint=call.compute_fingerprint())
    call.refresh_from_db()
