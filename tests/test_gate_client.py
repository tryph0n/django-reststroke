import asyncio
import subprocess
import sys
import time
from datetime import UTC, datetime

import pytest
from gate_servers import StubReststroke, closed_port

from reststroke.gate.client import Answer, ask_answer, ask_forward, send_call
from reststroke.gate.config import GateConfig

BODY = {
    "agent": "assistant",
    "requester": "requester",
    "server": "docs",
    "tool": "search",
    "arguments": {"query": "été", "limit": 10, "filters": {"tags": ["a"], "x": None}},
    "requester_message": "text-message-7f3a",
    "justification": "text-justification-7f3a",
    "evidence": "text-evidence-7f3a",
    "session_reference": "session-7f3a",
    "origin_reference": "origin-7f3a",
}
REFUSAL = Answer("no", error="no_answer")
DEADLINE = "2100-01-01T00:00:00+00:00"


@pytest.fixture
def stub():
    with StubReststroke() as stub:
        yield stub


def make_config(url, time_limit=5.0):
    return GateConfig(
        reststroke_url=url, reststroke_key="gate-9c2e", time_limit=time_limit
    )


@pytest.mark.parametrize(
    ("answer", "extra", "reason", "deadline"),
    [
        ("pending", {"deadline": DEADLINE}, "", datetime(2100, 1, 1, tzinfo=UTC)),
        ("yes", {}, "", None),
        ("no", {"reason": "reason-7f3a"}, "reason-7f3a", None),
    ],
)
def test_a_known_answer_is_kept(stub, answer, extra, reason, deadline):
    body = {"call": "42", "answer": answer, **extra}
    stub.set_route("POST", "/calls/", 201, body)
    stub.set_route("GET", "/calls/42/", 200, body)
    stub.set_route("POST", "/calls/42/forward/", 200, body)
    config = make_config(stub.url)
    expected = Answer(answer, call="42", reason=reason, deadline=deadline)
    assert asyncio.run(send_call(config, BODY)) == expected
    assert asyncio.run(ask_answer(config, "42")) == expected
    assert asyncio.run(ask_forward(config, "42")) == expected


BAD_ANSWERS = {
    "500-no-json": (500, b"<html>boom</html>", "arrival"),
    "400-error": (400, {"error": "unknown_agent"}, "arrival"),
    "200-at-arrival": (200, {"call": "42", "answer": "yes"}, "arrival"),
    "201-on-answer": (201, {"call": "42", "answer": "yes"}, "answer"),
    "201-on-forward": (201, {"call": "42", "answer": "yes"}, "forward"),
    "invalid-json": (201, b"{not json", "arrival"),
    "a-list": (201, ["yes"], "arrival"),
    "unknown-answer": (201, {"call": "42", "answer": "maybe"}, "arrival"),
    "no-call": (201, {"answer": "yes"}, "arrival"),
    "pending-no-deadline": (200, {"call": "42", "answer": "pending"}, "forward"),
    "pending-bad-deadline": (
        200,
        {"call": "42", "answer": "pending", "deadline": "tomorrow"},
        "answer",
    ),
    "pending-naive-deadline": (
        201,
        {"call": "42", "answer": "pending", "deadline": "2100-01-01T00:00:00"},
        "arrival",
    ),
    "pending-number-deadline": (
        201,
        {"call": "42", "answer": "pending", "deadline": 4102444800},
        "arrival",
    ),
    "pending-out-of-range-deadline": (
        201,
        {"call": "42", "answer": "pending", "deadline": "9999-12-31T23:59:59-23:59"},
        "arrival",
    ),
}


@pytest.mark.parametrize("case", BAD_ANSWERS)
def test_a_bad_answer_is_a_refusal(stub, case):
    status, body, route = BAD_ANSWERS[case]
    config = make_config(stub.url)
    if route == "arrival":
        stub.set_route("POST", "/calls/", status, body)
        assert asyncio.run(send_call(config, BODY)) == REFUSAL
    elif route == "answer":
        stub.set_route("GET", "/calls/42/", status, body)
        assert asyncio.run(ask_answer(config, "42")) == REFUSAL
    else:
        stub.set_route("POST", "/calls/42/forward/", status, body)
        assert asyncio.run(ask_forward(config, "42")) == REFUSAL


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"call": "42", "answer": "no", "reason": 5}, "bad_reason"),
        ({"call": "42", "answer": "yes", "requester": 5}, "bad_requester"),
    ],
)
def test_a_value_of_the_wrong_type_is_a_refusal_with_its_code(stub, caplog, body, code):
    stub.set_route("POST", "/calls/", 201, body)
    assert asyncio.run(send_call(make_config(stub.url), BODY)) == REFUSAL
    assert f"error={code}" in caplog.text


def test_an_out_of_range_deadline_is_logged_as_a_bad_deadline(stub, caplog):
    body = BAD_ANSWERS["pending-out-of-range-deadline"][1]
    stub.set_route("POST", "/calls/", 201, body)
    assert asyncio.run(send_call(make_config(stub.url), BODY)) == REFUSAL
    assert "error=bad_deadline" in caplog.text


def test_a_late_answer_is_a_refusal(stub):
    stub.set_route("POST", "/calls/", 201, {"call": "42", "answer": "yes"}, delay=2)
    config = make_config(stub.url, time_limit=0.5)
    start = time.monotonic()
    assert asyncio.run(send_call(config, BODY)) == REFUSAL
    assert time.monotonic() - start < 1.5


@pytest.mark.parametrize("route", ["arrival", "answer", "forward"])
def test_a_stopped_reststroke_is_a_refusal(route):
    config = make_config(f"http://127.0.0.1:{closed_port()}/reststroke/")
    if route == "arrival":
        assert asyncio.run(send_call(config, BODY)) == REFUSAL
    elif route == "answer":
        assert asyncio.run(ask_answer(config, "42")) == REFUSAL
    else:
        assert asyncio.run(ask_forward(config, "42")) == REFUSAL


def test_the_forward_request_names_the_call(stub):
    stub.set_route("POST", "/calls/42/forward/", 200, {"call": "42", "answer": "yes"})
    asyncio.run(ask_forward(make_config(stub.url), "42"))
    (request,) = stub.requests
    assert request["method"] == "POST"
    assert request["path"] == "/reststroke/calls/42/forward/"
    assert request["headers"]["content-type"] == "application/json"
    assert request["body"] == {}


def test_the_body_carries_every_field(stub):
    stub.set_route(
        "POST",
        "/calls/",
        201,
        {"call": "42", "answer": "pending", "deadline": DEADLINE},
    )
    asyncio.run(send_call(make_config(stub.url), BODY))
    (request,) = stub.requests
    assert request["method"] == "POST"
    assert request["path"] == "/reststroke/calls/"
    assert request["headers"]["content-type"] == "application/json"
    assert request["body"] == BODY


def test_the_gate_imports_no_django():
    code = (
        "import sys\n"
        "import reststroke.gate.config, reststroke.gate.client\n"
        "assert not [m for m in sys.modules if m.split('.')[0] == 'django'], 'django'\n"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "error",
    ["marker-7f3a\nforged line", "x" * 65, "Marker 7f3a"],
    ids=["multi-line", "long", "not-a-code"],
)
def test_the_error_text_of_reststroke_stays_out_of_the_log(stub, caplog, error):
    stub.set_route("POST", "/calls/", 400, {"error": error})
    assert asyncio.run(send_call(make_config(stub.url), BODY)) == REFUSAL
    assert "status=400" in caplog.text
    assert error not in caplog.text
    assert "marker-7f3a" not in caplog.text


def test_a_short_error_code_of_reststroke_is_logged(stub, caplog):
    stub.set_route("POST", "/calls/", 400, {"error": "unknown_agent"})
    assert asyncio.run(send_call(make_config(stub.url), BODY)) == REFUSAL
    assert "error=unknown_agent" in caplog.text
