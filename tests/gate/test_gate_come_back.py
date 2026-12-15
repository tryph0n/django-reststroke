import asyncio
import base64
import json
import time
from dataclasses import replace

import pytest
from agents import make_agent
from declarations import OPEN
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from gate_helpers import (
    ACCEPTED,
    ARGUMENTS,
    AT_DEADLINE,
    DEADLINE,
    DOCS_KEY,
    EXPIRED,
    FIELDS,
    KEY_META,
    META,
    PENDING,
    WEB_KEY,
    YES,
    Session,
    accepted,
    agent_text,
    assert_still_pending,
    call_gate,
    forwards_to,
    make_config,
    pending_handle,
    reports_to,
    served_definition,
    texts,
    tool_calls,
)
from gate_keys import HANDLE_SECRET_FILE
from gate_process import running_gate
from requesters import make_requester
from rules import rule_in_force
from test_gate_forward import real_setup
from tools import person, reviewed_tool

from reststroke.calls.decisions import decide
from reststroke.gate import handle as gate_handle
from reststroke.gate.config import HANDLE_SECRET_PREFIX, ToolServer
from reststroke.gate.server import META_PREFIX, build_gate
from reststroke.models import AgentToolRight, Call, Decision, Rule, Tool
from reststroke.statuses import CallStatus


def test_after_an_acceptance_the_come_back_forwards_the_exact_call(stub, docs, web):
    arguments = {"query": "éè中", "limit": 10, "ratio": 1.5, "filters": {"a": None}}
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))

    handle = pending_handle(session.arrive(arguments))
    assert tool_calls(docs, web) == []
    stub.set_route("GET", "/calls/42/", 200, accepted("docs_search", arguments))
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    result = session.come_back(handle)

    assert not result.is_error
    assert texts(result) == ["found éè中 on docs"]
    assert [call["arguments"] for call in docs.calls] == [arguments]
    assert docs.calls[0]["tool"] == "search"
    assert docs.calls[0]["headers"]["authorization"] == f"Bearer {DOCS_KEY}"
    assert web.calls == []


def test_after_a_refusal_the_come_back_gives_the_reason(stub, docs, web):
    reason = "reason-7f3a"
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))

    handle = pending_handle(session.arrive())
    stub.set_route(
        "GET", "/calls/42/", 200, {"call": "42", "answer": "no", "reason": reason}
    )
    result = session.come_back(handle)

    assert agent_text(result) == {"answer": "no", "reason": reason}
    assert tool_calls(docs, web) == []


def test_a_come_back_while_pending_keeps_the_handle(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("GET", "/calls/42/", 200, PENDING)
    session = Session(make_config(stub.url, docs, web))

    handle = pending_handle(session.arrive())
    assert pending_handle(session.come_back(handle)) == handle
    again = session.come_back(handle)
    assert pending_handle(again) == handle
    assert agent_text(again)["deadline"] == DEADLINE

    gets = [request for request in stub.requests if request["method"] == "GET"]
    assert len(gets) == 2
    assert tool_calls(docs, web) == []
    stub.set_route("GET", "/calls/42/", 200, ACCEPTED)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    result = session.come_back(handle)
    assert not result.is_error
    assert len(docs.calls) == 1


RAN = {"call": "42", "answer": "no", "reason": ""}


def test_a_handle_works_once(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))

    handle = pending_handle(session.arrive())
    stub.set_route("GET", "/calls/42/", 200, (ACCEPTED, RAN))
    stub.set_route("POST", "/calls/42/forward/", 200, (YES, RAN))
    session.come_back(handle)
    again = session.come_back(handle)

    assert agent_text(again) == {"answer": "no", "reason": ""}
    assert len(docs.calls) == 1
    assert len(forwards_to(stub)) == 1


OTHER_KEY_META = {META_PREFIX + "agent_key": "other-agent-key-7f3a"}


@pytest.mark.parametrize(
    ("meta", "refusal"),
    [
        (OTHER_KEY_META, {"answer": "no", "error": "unknown_handle"}),
        (
            {},
            {"answer": "no", "error": "missing_field", "field": "agent_key"},
        ),
        (
            {META_PREFIX + "agent_key": "key-\ud800"},
            {"answer": "no", "error": "unknown_handle"},
        ),
        (
            {META_PREFIX + "agent_key": "key-\x00"},
            {"answer": "no", "error": "unknown_handle"},
        ),
    ],
    ids=["other_agent", "no_key", "lone_surrogate", "nul"],
)
def test_an_agent_that_did_not_send_the_call_cannot_come_back_for_it(
    stub, docs, web, meta, refusal
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())
    stub.set_route("GET", "/calls/42/", 200, ACCEPTED)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)

    refused = session.come_back(handle, meta)

    assert agent_text(refused) == refusal
    assert len(stub.requests) == 1
    assert tool_calls(docs, web) == []
    assert not session.come_back(handle).is_error
    assert len(docs.calls) == 1


def test_another_agent_learns_nothing_when_the_deadline_is_past(
    stub, docs, web, monkeypatch
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())
    monkeypatch.setattr(gate_handle, "now", lambda: AT_DEADLINE)

    other = session.come_back(handle, OTHER_KEY_META)
    owner = session.come_back(handle)

    assert agent_text(other) == {"answer": "no", "error": "unknown_handle"}
    assert agent_text(owner) == EXPIRED
    assert len(stub.requests) == 1


def test_an_unknown_handle_is_refused(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))
    real = pending_handle(session.arrive())
    handle = real[:60] + ("A" if real[60] != "A" else "B") + real[61:]
    asked = len(stub.requests)

    result = session.come_back(handle)

    assert agent_text(result) == {"answer": "no", "error": "unknown_handle"}
    assert len(stub.requests) == asked


def test_a_gate_that_no_longer_serves_the_server_of_the_call_runs_nothing(
    stub, docs, web, caplog
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    handle = pending_handle(Session(make_config(stub.url, docs, web)).arrive())
    stub.set_route("GET", "/calls/42/", 200, ACCEPTED)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    restarted = replace(
        make_config(stub.url, docs, web),
        servers=(ToolServer("web", web.url, WEB_KEY),),
    )

    result = Session(restarted).come_back(handle)

    assert agent_text(result) == {"answer": "no", "error": "no_answer"}
    assert "code=unknown_server" in caplog.text
    assert forwards_to(stub) == []
    assert tool_calls(docs, web) == []


def test_a_come_back_after_the_deadline_says_the_call_expired(
    stub, docs, web, monkeypatch
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("POST", "/calls/42/forward/", 200, PENDING)
    stub.set_route("GET", "/calls/42/", 200, ACCEPTED)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())
    asked = len(stub.requests)

    monkeypatch.setattr(gate_handle, "now", lambda: AT_DEADLINE)
    result = session.come_back(handle)

    assert agent_text(result) == EXPIRED
    assert len(stub.requests) == asked
    assert tool_calls(docs, web) == []


def test_a_pending_answer_past_its_deadline_gives_no_handle(
    stub, docs, web, monkeypatch
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("POST", "/calls/42/forward/", 200, PENDING)
    monkeypatch.setattr(gate_handle, "now", lambda: AT_DEADLINE)

    result = call_gate(make_config(stub.url, docs, web))

    assert agent_text(result) == EXPIRED
    assert tool_calls(docs, web) == []


@pytest.mark.parametrize("later", ["yes", "pending"])
def test_a_deadline_that_passes_during_the_come_back_stops_the_call(
    stub, docs, web, monkeypatch, later
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("GET", "/calls/42/", 200, ACCEPTED if later == "yes" else PENDING)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())

    def pass_the_deadline(method, path):
        if method == "GET":
            monkeypatch.setattr(gate_handle, "now", lambda: AT_DEADLINE)

    stub.on_request = pass_the_deadline
    result = session.come_back(handle)

    assert agent_text(result) == EXPIRED
    assert forwards_to(stub) == []
    assert tool_calls(docs, web) == []
    assert agent_text(session.come_back(handle)) == EXPIRED
    assert len([r for r in stub.requests if r["method"] == "GET"]) == 1


def test_the_come_back_tool_states_how_long_a_handle_lives(stub, docs, web):
    config = make_config(stub.url, docs, web)

    async def run():
        async with Client(build_gate(config)) as client:
            return await client.list_tools()

    (tool,) = [tool for tool in asyncio.run(run()) if tool.name == "reststroke-answer"]

    assert "A handle lives until the deadline of its call" in tool.description
    assert "call_expired" in tool.description
    assert "A restart of the gate keeps the handle" in tool.description
    assert "a come back after the call ran gets no with an empty" in tool.description
    assert "call_changed" in tool.description
    assert "After a failure of reststroke" in tool.description
    assert (
        "cancel this call before the gate starts to send the call" in tool.description
    )


def test_the_pending_result_gives_the_deadline_of_the_handle_rounded_down(
    stub, docs, web
):
    stub.set_route(
        "POST", "/calls/", 201, {**PENDING, "deadline": "2100-01-01T00:00:00.987+00:00"}
    )

    result = call_gate(make_config(stub.url, docs, web))

    assert agent_text(result)["deadline"] == DEADLINE


def test_a_pending_answer_that_no_handle_can_hold_gives_no_answer_and_no_handle(
    stub, docs, web, caplog
):
    stub.set_route("POST", "/calls/", 201, {**PENDING, "call": "x" * 33})

    result = call_gate(make_config(stub.url, docs, web))

    assert agent_text(result) == {"answer": "no", "error": "no_answer"}
    assert "code=bad_call" in caplog.text
    assert tool_calls(docs, web) == []


def with_content(**changes):
    return {**ACCEPTED, **changes}


@pytest.mark.parametrize(
    "later",
    [
        {key: value for key, value in ACCEPTED.items() if key != "arguments"},
        with_content(arguments=None),
        with_content(arguments=["a"]),
        with_content(server=7),
        with_content(tool=""),
        with_content(arguments={"query": float("nan")}),
        with_content(arguments={"query": float("inf")}),
    ],
    ids=[
        "no_arguments",
        "null_arguments",
        "list_arguments",
        "int_server",
        "empty_tool",
        "nan_argument",
        "infinite_argument",
    ],
)
def test_a_later_answer_yes_with_no_usable_content_stays_pending(
    stub, docs, web, caplog, later
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())
    stub.set_route("GET", "/calls/42/", 200, later)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)

    result = session.come_back(handle)

    assert pending_handle(result) == handle
    assert "code=bad_content" in caplog.text
    assert forwards_to(stub) == []
    assert tool_calls(docs, web) == []


@pytest.mark.parametrize(
    "later",
    [
        with_content(server="web"),
        with_content(tool="fetch"),
        with_content(arguments={"query": "other-7f3a"}),
        with_content(requester="other-7f3a"),
    ],
    ids=["server", "tool", "arguments", "requester"],
)
def test_a_call_whose_content_differs_from_the_handle_is_not_forwarded(
    stub, docs, web, caplog, later
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())
    stub.set_route("GET", "/calls/42/", 200, later)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)

    result = session.come_back(handle)

    assert agent_text(result) == {"answer": "no", "error": "call_changed"}
    assert "call 42 changed" in caplog.text
    assert "other-7f3a" not in caplog.text
    assert forwards_to(stub) == []
    assert tool_calls(docs, web) == []


COME_BACK_FAILURES = {
    "500": (500, b"<html>boom</html>", 0),
    "late": (200, YES, 2),
}


def test_a_come_back_with_reststroke_stopped_or_late_keeps_the_handle(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web, time_limit=0.5))

    handle = pending_handle(session.arrive())
    status, body, delay = COME_BACK_FAILURES["late"]
    stub.set_route("GET", "/calls/42/", status, body, delay=delay)
    started = time.monotonic()
    result = session.come_back(handle)

    assert time.monotonic() - started < 1.5
    assert_still_pending(result, handle)
    assert_still_pending(session.come_back(handle), handle)
    assert tool_calls(docs, web) == []


def test_the_come_back_after_a_failure_of_reststroke_gets_the_answer(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web, time_limit=0.5))
    handle = pending_handle(session.arrive())
    status, body, delay = COME_BACK_FAILURES["500"]
    stub.set_route("GET", "/calls/42/", status, body, delay=delay)
    assert_still_pending(session.come_back(handle), handle)

    stub.set_route("GET", "/calls/42/", 200, (ACCEPTED, RAN))
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    again = session.come_back(handle)

    assert not again.is_error
    assert len(tool_calls(docs, web)) == 1
    assert agent_text(session.come_back(handle)) == {"answer": "no", "reason": ""}


@pytest.mark.parametrize("failing", ["answer", "forward"])
def test_a_failure_of_reststroke_at_the_deadline_gets_call_expired(
    stub, docs, web, monkeypatch, failing
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())
    stub.set_route("GET", "/calls/42/", 500 if failing == "answer" else 200, ACCEPTED)

    failing_method = "GET" if failing == "answer" else "POST"

    def pass_the_deadline(method, path):
        if method == failing_method:
            monkeypatch.setattr(gate_handle, "now", lambda: AT_DEADLINE)

    stub.on_request = pass_the_deadline
    result = session.come_back(handle)

    assert agent_text(result) == EXPIRED
    assert agent_text(session.come_back(handle)) == EXPIRED
    assert tool_calls(docs, web) == []


FORWARD_FAILED = {"answer": "no", "error": "forward_failed"}


def assert_no_tool_secret(result, docs):
    shown = json.dumps(texts(result))
    assert DOCS_KEY not in shown
    assert docs.url not in shown
    assert f":{docs.url.split(':')[-1].split('/')[0]}" not in shown


def test_a_tool_error_after_a_come_back_reaches_the_agent(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))

    handle = pending_handle(session.arrive({}, tool="docs_fail"))
    stub.set_route("GET", "/calls/42/", 200, accepted("docs_fail", {}))
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    result = session.come_back(handle)

    assert result.is_error
    assert texts(result) == ["tool-error-7f3a"]
    assert len(docs.calls) == 1


def test_a_tool_error_at_arrival_reaches_the_agent(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)

    result = call_gate(make_config(stub.url, docs, web), "docs_fail", {})

    assert result.is_error
    assert "tool-error-7f3a" in texts(result)[0]


def test_a_stopped_tool_after_a_come_back_gives_a_fixed_refusal(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))

    handle = pending_handle(session.arrive())
    stub.set_route("GET", "/calls/42/", 200, (ACCEPTED, RAN))
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    docs.stop()
    result = session.come_back(handle)

    assert agent_text(result) == FORWARD_FAILED
    assert_no_tool_secret(result, docs)
    assert reports_to(stub) == []
    again = session.come_back(handle)
    assert agent_text(again) == {"answer": "no", "reason": ""}


def test_a_stopped_tool_at_arrival_gives_a_fixed_refusal(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    stub.on_request = lambda method, path: docs.stop()

    result = call_gate(make_config(stub.url, docs, web))

    assert agent_text(result) == FORWARD_FAILED
    assert_no_tool_secret(result, docs)
    assert reports_to(stub) == []


def test_two_come_backs_at_once_forward_once(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())
    stub.set_route("GET", "/calls/42/", 200, ACCEPTED, delay=0.3)
    stub.set_route("POST", "/calls/42/forward/", 200, (YES, RAN))

    async def run():
        async with Client(session.gate) as client:
            return await asyncio.gather(
                *[
                    client.call_tool(
                        "reststroke-answer",
                        {"handle": handle},
                        meta=KEY_META,
                        raise_on_error=False,
                    )
                    for _ in range(2)
                ]
            )

    results = asyncio.run(run())

    assert sorted(result.is_error for result in results) == [False, True]
    done = next(result for result in results if not result.is_error)
    late = next(result for result in results if result.is_error)
    assert texts(done) == ["found été on docs"]
    assert agent_text(late) == {"answer": "no", "reason": ""}
    assert len(forwards_to(stub)) == 2
    assert len(docs.calls) == 1


@pytest.mark.django_db(transaction=True)
def test_a_real_reststroke_accept_rule_reaches_the_tool_once(live_server, docs, web):
    agent = make_agent()
    tool = reviewed_tool(
        server="docs",
        name="search",
        sends_data_out=False,
        arguments=OPEN,
        definition=served_definition(docs, "search"),
    )
    AgentToolRight.objects.create(agent=agent, tool=tool)
    make_requester(tool)
    rule_in_force(tool, Rule.Effect.ACCEPT)
    config = make_config(live_server.url + "/reststroke/", docs, web)

    result = call_gate(config)

    assert not result.is_error
    assert len(docs.calls) == 1
    assert web.calls == []
    assert Call.objects.get().outcome == Call.Outcome.SUCCEEDED


@pytest.mark.django_db(transaction=True)
def test_a_real_reststroke_refuse_rule_gives_its_reason(live_server, docs, web):
    make_agent()
    person("requester")
    tool = Tool.objects.create(server="docs", name="search", arguments=OPEN)
    rule_in_force(tool, Rule.Effect.REFUSE)
    config = make_config(live_server.url + "/reststroke/", docs, web)

    result = call_gate(config)

    assert agent_text(result) == {"answer": "no", "reason": "refused_by_rule"}
    assert tool_calls(docs, web) == []


def agent_call(url, tool, arguments, meta):
    """Send one call through a gate process, with a new MCP client each time."""

    async def run():
        transport = StreamableHttpTransport(url, auth=FIELDS["agent_key"])
        async with Client(transport) as client:
            return await client.call_tool(
                tool, arguments, meta=meta, raise_on_error=False
            )

    return asyncio.run(run())


@pytest.mark.parametrize("secret", ["same", "new"])
@pytest.mark.django_db(transaction=True)
def test_a_restarted_gate_keeps_a_handle_only_with_the_same_secret(
    live_server, docs, web, tmp_path, secret
):
    decider, _ = real_setup()
    reststroke_url = live_server.url + "/reststroke/"
    with running_gate(tmp_path, reststroke_url, docs, web, name="first") as url:
        handle = pending_handle(agent_call(url, "docs_search", ARGUMENTS, META))
    secret_file = HANDLE_SECRET_FILE
    if secret == "new":
        secret_file = tmp_path / "new.secret"
        body = base64.urlsafe_b64encode(bytes([7]) * 32).decode().rstrip("=")
        secret_file.write_text(HANDLE_SECRET_PREFIX + body + "\n")

    with running_gate(
        tmp_path, reststroke_url, docs, web, secret_file=secret_file, name="second"
    ) as url:
        call = Call.objects.get()
        decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)
        result = agent_call(url, "reststroke-answer", {"handle": handle}, KEY_META)

    call.refresh_from_db()
    if secret == "same":
        assert not result.is_error
        assert texts(result) == ["found été on docs"]
        assert len(docs.calls) == 1
        assert call.status == CallStatus.FORWARDED
        assert call.outcome == Call.Outcome.SUCCEEDED
    else:
        assert agent_text(result) == {"answer": "no", "error": "unknown_handle"}
        assert tool_calls(docs, web) == []
        assert call.status == CallStatus.ACCEPTED
