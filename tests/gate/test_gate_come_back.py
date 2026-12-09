import asyncio
import json
import threading
import time
from datetime import UTC, datetime

import pytest
from agents import make_agent
from declarations import OPEN
from django.contrib.auth import get_user_model
from fastmcp import Client
from gate_helpers import (
    AT_DEADLINE,
    DEADLINE,
    DOCS_KEY,
    EXPIRED,
    KEY_META,
    PENDING,
    YES,
    Session,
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
from requesters import make_requester
from rules import rule_in_force
from tools import reviewed_tool

from reststroke.gate import pending
from reststroke.gate.pending import KeptCall, PendingStore
from reststroke.gate.server import META_PREFIX, build_gate
from reststroke.models import AgentToolRight, Call, Rule, Tool


def test_after_an_acceptance_the_come_back_forwards_the_exact_call(stub, docs, web):
    arguments = {"query": "éè中", "limit": 10, "ratio": 1.5, "filters": {"a": None}}
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))

    handle = pending_handle(session.arrive(arguments))
    assert tool_calls(docs, web) == []
    stub.set_route("GET", "/calls/42/", 200, YES)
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
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    result = session.come_back(handle)
    assert not result.is_error
    assert len(docs.calls) == 1


def test_a_handle_works_once(stub, docs, web):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))

    handle = pending_handle(session.arrive())
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    stub.set_route(
        "GET", "/calls/42/", 200, {"call": "42", "answer": "yes", "reason": "r"}
    )
    session.come_back(handle)
    again = session.come_back(handle)

    assert agent_text(again) == {"answer": "no", "error": "unknown_handle"}
    assert len(docs.calls) == 1
    assert len([r for r in stub.requests if r["method"] == "GET"]) == 1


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
    ],
    ids=["other_agent", "no_key", "lone_surrogate"],
)
def test_an_agent_that_did_not_send_the_call_cannot_come_back_for_it(
    stub, docs, web, meta, refusal
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)

    refused = session.come_back(handle, meta)

    assert agent_text(refused) == refusal
    assert len(stub.requests) == 1
    assert tool_calls(docs, web) == []
    assert not session.come_back(handle).is_error
    assert len(docs.calls) == 1


def test_an_unknown_handle_is_refused(stub, docs, web):
    session = Session(make_config(stub.url, docs, web))

    result = session.come_back("not-a-handle")

    assert agent_text(result) == {"answer": "no", "error": "unknown_handle"}
    assert stub.requests == []


def test_a_come_back_after_the_deadline_says_the_call_expired(
    stub, docs, web, monkeypatch
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("POST", "/calls/42/forward/", 200, PENDING)
    stub.set_route("GET", "/calls/42/", 200, YES)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())
    asked = len(stub.requests)

    monkeypatch.setattr(pending, "now", lambda: AT_DEADLINE)
    result = session.come_back(handle)

    assert agent_text(result) == EXPIRED
    assert len(stub.requests) == asked
    assert tool_calls(docs, web) == []


def test_a_pending_answer_past_its_deadline_gives_no_handle(
    stub, docs, web, monkeypatch
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("POST", "/calls/42/forward/", 200, PENDING)
    monkeypatch.setattr(pending, "now", lambda: AT_DEADLINE)

    result = call_gate(make_config(stub.url, docs, web))

    assert agent_text(result) == EXPIRED
    assert tool_calls(docs, web) == []


@pytest.mark.parametrize("later", ["yes", "pending"])
def test_a_deadline_that_passes_during_the_come_back_stops_the_call(
    stub, docs, web, monkeypatch, later
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    stub.set_route("GET", "/calls/42/", 200, YES if later == "yes" else PENDING)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())

    def pass_the_deadline(method, path):
        if method == "GET":
            monkeypatch.setattr(pending, "now", lambda: AT_DEADLINE)

    stub.on_request = pass_the_deadline
    result = session.come_back(handle)

    assert agent_text(result) == EXPIRED
    assert forwards_to(stub) == []
    assert tool_calls(docs, web) == []
    assert agent_text(session.come_back(handle)) == EXPIRED
    assert len([r for r in stub.requests if r["method"] == "GET"]) == 1


def test_a_handle_past_its_deadline_leaves_the_memory(monkeypatch):
    store = PendingStore()
    sooner = datetime(2099, 1, 1, tzinfo=UTC)
    first = store.keep(KeptCall("docs", "search", {}, "41", sooner, ""))
    monkeypatch.setattr(pending, "now", lambda: sooner)

    second = store.keep(KeptCall("docs", "search", {}, "42", AT_DEADLINE, ""))

    assert list(store._kept) == [second]
    assert store.take(first, "") is None
    assert pending.handle_expired(first)
    assert not pending.handle_expired(second)


def test_the_come_back_tool_states_how_long_a_handle_lives(stub, docs, web):
    config = make_config(stub.url, docs, web)

    async def run():
        async with Client(build_gate(config)) as client:
            return await client.list_tools()

    (tool,) = [tool for tool in asyncio.run(run()) if tool.name == "reststroke-answer"]

    assert "A handle lives until the deadline of its call" in tool.description
    assert "call_expired" in tool.description
    assert "after a failure of reststroke" in tool.description
    assert (
        "cancel this call before the gate starts to send the call" in tool.description
    )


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

    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    again = session.come_back(handle)

    assert not again.is_error
    assert len(tool_calls(docs, web)) == 1
    assert agent_text(session.come_back(handle)) == {
        "answer": "no",
        "error": "unknown_handle",
    }


@pytest.mark.parametrize("failing", ["answer", "forward"])
def test_a_failure_of_reststroke_at_the_deadline_keeps_no_handle(
    stub, docs, web, monkeypatch, failing
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())
    stub.set_route("GET", "/calls/42/", 500 if failing == "answer" else 200, YES)

    failing_method = "GET" if failing == "answer" else "POST"

    def pass_the_deadline(method, path):
        if method == failing_method:
            monkeypatch.setattr(pending, "now", lambda: AT_DEADLINE)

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
    stub.set_route("GET", "/calls/42/", 200, YES)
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
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)
    docs.stop()
    result = session.come_back(handle)

    assert agent_text(result) == FORWARD_FAILED
    assert_no_tool_secret(result, docs)
    assert reports_to(stub) == []
    again = session.come_back(handle)
    assert agent_text(again) == {"answer": "no", "error": "unknown_handle"}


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
    stub.set_route("GET", "/calls/42/", 200, YES, delay=0.3)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)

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
    held = next(result for result in results if result.is_error)
    assert texts(done) == ["found été on docs"]
    assert_still_pending(held, handle)
    assert len(docs.calls) == 1


@pytest.mark.parametrize(
    ("meta", "second"),
    [(KEY_META, "pending"), (OTHER_KEY_META, "unknown_handle")],
    ids=["same_key", "other_key"],
)
def test_a_come_back_while_the_handle_is_held_leaves_it_to_the_first(
    stub, docs, web, meta, second
):
    stub.set_route("POST", "/calls/", 201, PENDING)
    session = Session(make_config(stub.url, docs, web))
    handle = pending_handle(session.arrive())
    stub.set_route("GET", "/calls/42/", 200, PENDING)
    reached, release = threading.Event(), threading.Event()

    def hold(method, path):
        reached.set()
        release.wait(30)

    stub.on_request = hold

    async def run():
        async with Client(session.gate) as client:
            first = asyncio.ensure_future(
                client.call_tool(
                    "reststroke-answer",
                    {"handle": handle},
                    meta=KEY_META,
                    raise_on_error=False,
                )
            )
            try:
                await asyncio.to_thread(reached.wait, 30)
                held = await client.call_tool(
                    "reststroke-answer",
                    {"handle": handle},
                    meta=meta,
                    raise_on_error=False,
                )
            finally:
                release.set()
            return held, await first

    held, first = asyncio.run(run())

    assert len([r for r in stub.requests if r["method"] == "GET"]) == 1
    assert_still_pending(first, handle)
    if second == "pending":
        assert_still_pending(held, handle)
    else:
        assert agent_text(held) == {"answer": "no", "error": "unknown_handle"}
    stub.on_request = None
    stub.set_route("GET", "/calls/42/", 200, YES)
    stub.set_route("POST", "/calls/42/forward/", 200, YES)

    assert not session.come_back(handle).is_error
    assert len(tool_calls(docs, web)) == 1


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
    get_user_model().objects.create_user("requester")
    tool = Tool.objects.create(server="docs", name="search", arguments=OPEN)
    rule_in_force(tool, Rule.Effect.REFUSE)
    config = make_config(live_server.url + "/reststroke/", docs, web)

    result = call_gate(config)

    assert agent_text(result) == {"answer": "no", "reason": "refused_by_rule"}
    assert tool_calls(docs, web) == []
