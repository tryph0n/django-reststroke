"""Helpers for the demo tests that send requests of the gate to reststroke.

A copy of what the demo tests use of ``tests/arrival_requests.py``: they do not
import a file of ``tests/``, because they leave this repository with the demo.
"""

from demo_gate_keys import gate_client
from demo_users import agent_key, make_known, search_tool
from django.urls import reverse

from reststroke.models import Call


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


def make_waiting_call(tool=None, **changes):
    """Make the gate know ``tool`` (default: the search tool), post an arrival with
    the fields ``changes`` and return the stored call, which waits for a person.
    """
    make_known(tool or search_tool())
    answer = arrival_answer(gate_client(), **arrival_body(**changes))
    return Call.objects.get(pk=answer["call"])


def post_forward(call_id, client=None):
    """Post the forward of the call ``call_id`` and return the response."""
    return (client or gate_client()).post(
        reverse("reststroke:forward", args=[call_id]),
        {},
        content_type="application/json",
    )


def change_field(call, **fields):
    """Change fields of a stored call, then store its new fingerprint."""
    Call.objects.filter(pk=call.pk).update(**fields)
    call.refresh_from_db()
    Call.objects.filter(pk=call.pk).update(fingerprint=call.compute_fingerprint())
    call.refresh_from_db()
