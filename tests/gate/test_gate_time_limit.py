import asyncio
import logging

import httpx2
import pytest
from gate_helpers import YES, logged_fields, make_config

from reststroke.gate.client import send_call
from reststroke.utils.log_fields import Event

BODY = {"requester": "requester"}
HTTPX_DEFAULT_SCALED_DOWN = 0.3


@pytest.fixture
def short_httpx_default(monkeypatch):
    """Give a client with no ``timeout`` a short one, as httpx2 does with 5 seconds.

    The default of httpx2 is 5 seconds without network activity. A stand-in with
    the same rule, scaled down, lets the test show it without waiting 5 seconds.
    """
    real = httpx2.AsyncClient

    class Client(real):
        def __init__(self, **options):
            options.setdefault("timeout", HTTPX_DEFAULT_SCALED_DOWN)
            super().__init__(**options)

    monkeypatch.setattr(httpx2, "AsyncClient", Client)


def _send(stub, docs, web, time_limit):
    config = make_config(stub.url, docs, web, time_limit=time_limit)
    return asyncio.run(send_call(config, BODY))


def test_an_answer_later_than_the_default_of_httpx_but_within_time_limit_arrives(
    stub, docs, web, short_httpx_default
):
    stub.set_route("POST", "/calls/", 201, YES, delay=1)

    answer = _send(stub, docs, web, time_limit=5)

    assert answer.answer == "yes"


def test_the_end_of_time_limit_ends_the_request_and_logs_timeout_error(
    stub, docs, web, short_httpx_default, caplog
):
    stub.set_route("POST", "/calls/", 201, YES, delay=2)

    with caplog.at_level(logging.WARNING):
        answer = _send(stub, docs, web, time_limit=0.6)

    assert answer.answer == "no"
    assert [
        fields["reststroke_error_type"]
        for fields in logged_fields(caplog, Event.RESTSTROKE_NO_USABLE_ANSWER)
    ] == ["TimeoutError"]
