import re
import time

import pytest
from agents import make_agent
from arrival_requests import change_arguments, get_answer, post_forward
from declarations import OPEN
from django.urls import reverse
from gate_helpers import (
    ACCEPTED,
    ARGUMENTS,
    AT_DEADLINE,
    EXPIRED,
    PENDING,
    REFUSAL,
    STABLE_ID,
    YES,
    Session,
    accepted,
    agent_text,
    assert_still_pending,
    call_gate,
    forwards_to,
    logged_fields,
    make_config,
    pending_handle,
    reports_to,
    texts,
    tool_calls,
)
from tools import client_of, person

from reststroke.calls.decisions import decide
from reststroke.gate import handle as gate_handle
from reststroke.models import AuditEntry, Call, Decision, Tool
from reststroke.statuses import CallStatus


def test_yes_at_arrival_asks_the_forward_before_the_tool(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    order = []
    stub.on_request = lambda method, path: order.append((method, path, len(docs.calls)))

    result = call_gate(make_config(stub.url, docs, web))

    assert not result.is_error
    assert order == [
        ("POST", "/reststroke/calls/", 0),
        ("POST", "/reststroke/calls/42/forward/", 0),
        ("POST", "/reststroke/calls/42/outcome/", 1),
    ]
    assert len(docs.calls) == 1
    (forward,) = forwards_to(stub)
    assert forward["headers"]["content-type"] == "application/json"
    assert forward["body"] == {}


@pytest.mark.parametrize("moment", ["arrival", "come_back"])
@pytest.mark.parametrize(
    ("tool", "outcome"), [("docs_search", "succeeded"), ("docs_fail", "failed")]
)
def test_the_gate_reports_the_outcome_when_the_tool_answers(
    stub, docs, web, moment, tool, outcome
):
    stub.set_route("POST", "/calls/", 201, YES if moment == "arrival" else PENDING)
    arguments = {} if tool == "docs_fail" else ARGUMENTS
    stub.set_route("GET", "/calls/42/", 200, accepted(tool, arguments))
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    stub.set_route(
        "POST", "/calls/42/outcome/", 200, {"call": "42", "outcome": outcome}
    )
    session = Session(make_config(stub.url, docs, web))

    result = session.arrive(arguments, tool=tool)
    if moment == "come_back":
        result = session.come_back(pending_handle(result))

    assert result.is_error == (outcome == "failed")
    assert len(docs.calls) == 1
    (report,) = reports_to(stub)
    assert report["method"] == "POST"
    assert report["path"] == "/reststroke/calls/42/outcome/"
    assert report["headers"]["content-type"] == "application/json"
    assert report["body"] == {"outcome": outcome}


@pytest.mark.parametrize(
    ("case", "fields"),
    [
        ("refused", {"reststroke_http_status": 409}),
        ("late", {"reststroke_error_type": "TimeoutError"}),
    ],
)
def test_a_failed_report_leaves_the_result_of_the_tool(
    stub, docs, web, case, fields, caplog
):
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    if case == "refused":
        stub.set_route("POST", "/calls/42/outcome/", 409, {"error": "outcome_not_open"})
    else:
        stub.set_route("POST", "/calls/42/outcome/", 200, {}, delay=2)
    config = make_config(stub.url, docs, web, time_limit=0.5)

    started = time.monotonic()
    result = call_gate(config)

    assert time.monotonic() - started < 2
    assert not result.is_error
    assert texts(result) == ["found été on docs"]
    assert len(reports_to(stub)) == 1
    assert "reststroke did not store the outcome" in caplog.text
    assert logged_fields(caplog, "outcome_not_stored") == [
        {
            "reststroke_event": "outcome_not_stored",
            "reststroke_call_id": "42",
            "reststroke_stable_id": STABLE_ID,
            **fields,
        }
    ]


def test_pending_on_forward_keeps_a_handle(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, PENDING)
    session = Session(make_config(stub.url, docs, web))

    handle = pending_handle(session.arrive())

    assert tool_calls(docs, web) == []
    stub.set_route("GET", "/calls/42/", 200, PENDING)
    assert pending_handle(session.come_back(handle)) == handle
    stub.set_route("GET", "/calls/42/", 200, ACCEPTED)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    assert not session.come_back(handle).is_error
    assert len(docs.calls) == 1


def test_pending_on_forward_at_come_back_leaves_the_handle_working(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("GET", "/calls/42/", 200, ACCEPTED)
    stub.set_route("POST", "/calls/42/forward/", 200, PENDING)
    session = Session(make_config(stub.url, docs, web))

    handle = pending_handle(session.arrive())
    assert pending_handle(session.come_back(handle)) == handle

    assert tool_calls(docs, web) == []
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    assert not session.come_back(handle).is_error
    assert len(docs.calls) == 1


@pytest.mark.parametrize("moment", ["arrival", "come_back"])
def test_no_on_forward_gives_the_reason(stub, docs, web, moment):
    refusal = {"call": "42", "answer": "no", "reason": "reason-7f3a"}
    stub.set_route("POST", "/calls/", 201, YES if moment == "arrival" else PENDING)
    stub.set_route("GET", "/calls/42/", 200, ACCEPTED)
    stub.set_route("POST", "/calls/42/forward/", 200, refusal)
    session = Session(make_config(stub.url, docs, web))

    result = session.arrive()
    if moment == "come_back":
        result = session.come_back(pending_handle(result))

    assert agent_text(result) == {"answer": "no", "reason": "reason-7f3a"}
    assert tool_calls(docs, web) == []


@pytest.mark.parametrize("moment", ["arrival", "come_back"])
@pytest.mark.parametrize(
    "given", ["other-person-7f3a", "\ud800"], ids=["name", "lone-surrogate"]
)
def test_a_yes_on_the_forward_with_another_requester_is_call_changed(
    stub, docs, web, moment, given, caplog
):
    other = {**YES, "requester": given}
    stub.set_route("POST", "/calls/", 201, YES if moment == "arrival" else PENDING)
    stub.set_route("GET", "/calls/42/", 200, ACCEPTED)
    stub.set_route("POST", "/calls/42/forward/", 200, other)
    session = Session(make_config(stub.url, docs, web))

    result = session.arrive()
    if moment == "come_back":
        result = session.come_back(pending_handle(result))

    assert agent_text(result) == {"answer": "no", "error": "call_changed"}
    assert tool_calls(docs, web) == []
    assert "call 42" in caplog.text
    assert given not in caplog.text


def test_a_failed_forward_request_at_the_arrival_is_no_answer(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, YES)

    result = call_gate(make_config(stub.url, docs, web))

    assert agent_text(result) == REFUSAL
    assert tool_calls(docs, web) == []


def test_a_failed_forward_request_at_the_come_back_keeps_the_handle(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("GET", "/calls/42/", 200, ACCEPTED)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())

    assert_still_pending(session.come_back(handle), handle)
    assert tool_calls(docs, web) == []
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    again = session.come_back(handle)

    assert not again.is_error
    assert len(tool_calls(docs, web)) == 1
    assert len(forwards_to(stub)) == 2


def cancelled_at(stub, session, handle, method, path, answer):
    """Make a come back that the agent cancels while reststroke has not answered."""
    stub.set_route(method, path, 200, answer, delay=1.5)
    session.cancelled_come_back(handle)
    stub.set_route(method, path, 200, answer)


def test_a_come_back_cancelled_while_waiting_for_the_answer_keeps_the_handle(
    stub, docs, web
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())

    cancelled_at(stub, session, handle, "GET", "/calls/42/", PENDING)
    assert_still_pending(session.come_back(handle), handle)
    stub.set_route("GET", "/calls/42/", 200, ACCEPTED)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    result = session.come_back(handle)

    assert not result.is_error
    assert len(tool_calls(docs, web)) == 1
    assert len(forwards_to(stub)) == 1


@pytest.mark.parametrize("recorded", [False, True])
def test_a_come_back_cancelled_during_the_forward_request_keeps_the_handle(
    stub, docs, web, recorded
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("GET", "/calls/42/", 200, ACCEPTED)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())

    after = {"call": "42", "answer": "no", "reason": ""} if recorded else YES
    cancelled_at(stub, session, handle, "POST", "/calls/42/forward/", after)
    result = session.come_back(handle)

    assert len(forwards_to(stub)) == 2
    if recorded:
        assert agent_text(result) == {"answer": "no", "reason": ""}
        assert tool_calls(docs, web) == []
    else:
        assert not result.is_error
        assert len(tool_calls(docs, web)) == 1


def test_a_come_back_cancelled_while_the_tool_runs_does_not_run_it_again(
    stub, docs, web
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("GET", "/calls/42/", 200, accepted("docs_slow", {}))
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive(tool="docs_slow", arguments={}))

    session.cancelled_come_back(handle, wait=1.0)

    assert [call["tool"] for call in docs.calls] == ["slow"]
    assert len(forwards_to(stub)) == 1
    # reststroke has recorded the forward: it now answers "no" with no reason.
    done = {"call": "42", "answer": "no", "reason": ""}
    stub.set_route("GET", "/calls/42/", 200, done)
    assert agent_text(session.come_back(handle)) == {"answer": "no", "reason": ""}
    assert len(forwards_to(stub)) == 1
    assert len(docs.calls) == 1


def test_a_come_back_cancelled_at_the_deadline_still_gets_call_expired(
    stub, docs, web, monkeypatch
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())
    stub.set_route("GET", "/calls/42/", 200, PENDING, delay=1.5)
    stub.on_request = lambda method, path: monkeypatch.setattr(
        gate_handle, "now", lambda: AT_DEADLINE
    )

    session.cancelled_come_back(handle)
    asked = len(stub.requests)

    assert agent_text(session.come_back(handle)) == EXPIRED
    assert len(stub.requests) == asked
    assert tool_calls(docs, web) == []


def test_a_come_back_after_a_recorded_forward_with_no_reply_gets_no(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("GET", "/calls/42/", 200, ACCEPTED)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())
    assert_still_pending(session.come_back(handle), handle)

    stub.set_route(
        "POST", "/calls/42/forward/", 200, {"call": "42", "answer": "no", "reason": ""}
    )
    again = session.come_back(handle)

    assert agent_text(again) == {"answer": "no", "reason": ""}
    assert tool_calls(docs, web) == []


def real_setup():
    make_agent()
    requester = person("requester")
    tool = Tool.objects.create(server="docs", name="search", arguments=OPEN)
    return person("decider", tool), requester


# Numbers that PostgreSQL gives back in another form (ADR-003).
LARGE_NUMBERS = {
    "query": "q",
    "filters": {"large": 1e16, "larger": 1e23, "zero": -0.0},
}


@pytest.mark.django_db(transaction=True)
def test_a_real_reststroke_forwards_an_accepted_call_once(live_server, docs, web):
    decider, _ = real_setup()
    session = Session(make_config(live_server.url + "/reststroke/", docs, web))

    handle = pending_handle(session.arrive(LARGE_NUMBERS))
    call = Call.objects.get()
    person_client = client_of(decider)
    page = person_client.get(reverse("reststroke_inbox:decision", args=[call.pk]))
    shown = re.search(
        r'name="fingerprint" value="([0-9a-zA-Z]*)"', page.content.decode()
    )
    assert shown
    person_client.post(
        reverse("reststroke_inbox:accept", args=[call.pk]),
        {"fingerprint": shown.group(1)},
    )
    result = session.come_back(handle)

    assert not result.is_error
    assert texts(result) == ["found q on docs"]
    assert len(docs.calls) == 1
    call.refresh_from_db()
    assert call.status == CallStatus.FORWARDED
    assert call.outcome == Call.Outcome.SUCCEEDED
    direct = post_forward(call.pk)
    assert direct.json() == {"call": str(call.pk), "answer": "no", "reason": ""}
    read = get_answer(call.pk)
    assert read.json() == {"call": str(call.pk), "answer": "no", "reason": ""}
    assert agent_text(session.come_back(handle)) == {"answer": "no", "reason": ""}
    assert len(docs.calls) == 1
    steps = [
        (entry.old_status, entry.new_status, entry.actor, entry.fingerprint)
        for entry in AuditEntry.objects.filter(call=call).order_by("pk")
        if entry.reason_code == ""
    ]
    assert steps == [
        ("", CallStatus.PENDING, None, ""),
        (CallStatus.PENDING, CallStatus.ACCEPTED, decider, shown.group(1)),
        (CallStatus.ACCEPTED, CallStatus.FORWARDED, None, shown.group(1)),
    ]


def change_stored_arguments(call, requester):
    change_arguments(call)


def rename_requester(call, requester):
    setattr(requester, requester.USERNAME_FIELD, "renamed-7f3a")
    requester.save()


@pytest.mark.parametrize("change", [change_stored_arguments, rename_requester])
@pytest.mark.django_db(transaction=True)
def test_a_call_changed_after_acceptance_is_not_forwarded_by_a_real_gate(
    live_server, docs, web, caplog, change
):
    decider, requester = real_setup()
    session = Session(make_config(live_server.url + "/reststroke/", docs, web))

    handle = pending_handle(session.arrive())
    call = Call.objects.get()
    decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)
    entries = AuditEntry.objects.filter(call=call).count()
    change(call, requester)
    result = session.come_back(handle)

    assert agent_text(result) == {"answer": "no", "error": "call_changed"}
    assert tool_calls(docs, web) == []
    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED
    assert AuditEntry.objects.filter(call=call).count() == entries
    assert f"call {call.pk} changed" in caplog.text
    assert "changed-7f3a" not in caplog.text
