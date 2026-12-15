"""The signal request_refused, sent for a request that the arrival refuses (#502)."""

import json
import uuid

import pytest
from arrival_requests import arrival_answer, arrival_body, post_arrival, post_body
from django.db import transaction
from django.test import Client
from django.urls import reverse
from gate_keys import gate_client
from requesters import make_known
from tools import search_tool

from reststroke.models import Call
from reststroke.signals import call_refused, request_refused

pytestmark = pytest.mark.django_db

SECRET = "secret-value-7f3a"


@pytest.fixture
def received():
    """Record the values of each ``request_refused`` that a receiver gets."""
    got = []

    def receiver(sender, **values):
        got.append(values)

    request_refused.connect(receiver, weak=False)
    yield got
    request_refused.disconnect(receiver)


@pytest.fixture
def commit(django_capture_on_commit_callbacks):
    return lambda: django_capture_on_commit_callbacks(execute=True)


@pytest.fixture
def known():
    make_known(search_tool())


def without(key):
    body = arrival_body()
    del body[key]
    return body


def raw(body, content_type="application/json"):
    return gate_client().post(
        reverse("reststroke:arrival"), body, content_type=content_type
    )


REFUSED = {
    "unsupported-media-type": (
        lambda: raw(f"secret {SECRET}", "text/plain"),
        415,
        "unsupported_media_type",
        "",
    ),
    "body-not-json": (lambda: raw(f"{{{SECRET}"), 400, "invalid_json", ""),
    "json-not-an-object": (lambda: raw(json.dumps([SECRET])), 400, "invalid_json", ""),
    "missing-agent-key": (
        lambda: post_body(without("agent_key")),
        422,
        "invalid_field",
        "agent_key",
    ),
    "missing-other-key": (
        lambda: post_body(without("requester")),
        422,
        "invalid_field",
        "requester",
    ),
    "unknown-agent": (
        lambda: post_arrival(agent_key=SECRET),
        403,
        "unknown_agent",
        "",
    ),
    "invalid-character": (
        lambda: post_arrival(requester=f"{SECRET}\x00"),
        422,
        "invalid_character",
        "",
    ),
    "unknown-requester": (
        lambda: post_arrival(requester=SECRET),
        422,
        "unknown_requester",
        "",
    ),
    "unknown-tool": (
        lambda: post_arrival(tool=SECRET),
        422,
        "unknown_tool",
        "",
    ),
}


@pytest.mark.parametrize(
    ("send", "status", "code", "field"), REFUSED.values(), ids=REFUSED.keys()
)
def test_each_error_of_the_arrival_sends_one_signal_with_its_code_and_no_value(
    known, received, commit, send, status, code, field
):
    with commit():
        response = send()

    expected = {"error": code, **({"field": field} if field else {})}
    assert (response.status_code, response.json()) == (status, expected)
    assert received == [
        {"signal": request_refused, "code": code, "field": field},
    ]
    assert Call.objects.count() == 0


def test_a_receiver_that_raises_leaves_the_answer_and_the_other_receivers(
    known, received, commit
):
    def failing(sender, **values):
        raise RuntimeError("receiver failed")

    request_refused.connect(failing, weak=False)
    try:
        with commit():
            response = post_arrival(tool=SECRET)
    finally:
        request_refused.disconnect(failing)

    assert (response.status_code, response.json()) == (
        422,
        {"error": "unknown_tool"},
    )
    assert [got["code"] for got in received] == ["unknown_tool"]


def test_the_setting_false_turns_the_signal_off(known, received, commit, settings):
    settings.RESTSTROKE_REFUSAL_SIGNAL = False

    with commit():
        response = post_arrival(tool=SECRET)

    assert response.status_code == 422
    assert received == []


def test_an_error_in_a_transaction_that_rolls_back_sends_nothing(
    known, received, commit
):

    class Rollback(Exception):
        pass

    with commit(), pytest.raises(Rollback), transaction.atomic():
        post_arrival(tool=SECRET)
        raise Rollback

    assert received == []


def test_the_requests_that_are_not_an_error_of_a_known_gate_send_no_signal(
    known, received, commit
):
    unknown = Client(headers={"Authorization": "Bearer not-a-gate-key"})
    arrival = reverse("reststroke:arrival")
    gate = gate_client()
    with commit():
        no_key = unknown.post(arrival, "{}", content_type="text/plain")
        bad_method = gate.get(arrival)
        key_check = gate.post(
            reverse("reststroke:agent_check"),
            {"agent_key": SECRET},
            content_type="application/json",
        )
        outcome = gate.post(
            reverse("reststroke:outcome", args=[uuid.uuid4()]),
            {"outcome": "succeeded"},
            content_type="application/json",
        )
        arrived = arrival_answer()

    assert (no_key.status_code, bad_method.status_code) == (401, 405)
    assert (key_check.status_code, outcome.status_code) == (403, 404)
    assert arrived["answer"] == "pending"
    assert received == []


def test_a_call_that_arrives_sends_no_refused_request_and_no_refused_call(
    known, received, commit
):
    refused_calls = []

    def receiver(sender, **values):
        refused_calls.append(values)

    call_refused.connect(receiver, weak=False)
    try:
        with commit():
            arrival_answer()
    finally:
        call_refused.disconnect(receiver)

    assert (received, refused_calls) == ([], [])
