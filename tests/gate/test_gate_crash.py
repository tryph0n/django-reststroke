import threading
import time
from io import StringIO

import pytest
from agents import make_agent
from declarations import OPEN
from django.core.management import call_command
from gate_helpers import (
    KEY_META,
    META,
    Session,
    agent_text,
    make_config,
    pending_handle,
    tool_calls,
)
from gate_process import running_gate
from test_gate_come_back import agent_call
from test_gate_forward import real_setup
from tools import person

from reststroke import views
from reststroke.calls.decisions import decide
from reststroke.models import Call, Decision, Tool
from reststroke.statuses import CallStatus

NO_REASON = {"answer": "no", "reason": ""}
UNKNOWN_PASS = "Expired calls: 0, unknown outcomes: 1, reminders: 0\n"


def accept(call, decider):
    decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)


def wait_until(condition):
    deadline = time.monotonic() + 15
    while not condition():
        assert time.monotonic() < deadline, "the condition did not hold in time"
        time.sleep(0.05)


@pytest.mark.django_db(transaction=True)
def test_django_stopped_after_the_forward_commit_gives_no_second_run(
    live_server, docs, web, settings, monkeypatch
):
    decider, _ = real_setup()
    session = Session(make_config(live_server.url + "/reststroke/", docs, web))
    handle = pending_handle(session.arrive())
    call = Call.objects.get()
    accept(call, decider)
    real_forward = views.forward_call

    def forward_then_crash(call_id):
        real_forward(call_id)
        raise RuntimeError("Django stopped after the commit")

    monkeypatch.setattr(views, "forward_call", forward_then_crash)
    crashed = session.come_back(handle)
    monkeypatch.undo()

    assert agent_text(crashed)["answer"] == "pending"
    assert agent_text(crashed)["handle"] == handle
    assert tool_calls(docs, web) == []
    call.refresh_from_db()
    assert call.status == CallStatus.FORWARDED
    assert call.outcome == ""

    assert agent_text(session.come_back(handle)) == NO_REASON
    assert tool_calls(docs, web) == []

    settings.RESTSTROKE_OUTCOME_SECONDS = 0
    out = StringIO()
    call_command("expire_calls", stdout=out)
    assert out.getvalue() == UNKNOWN_PASS
    call.refresh_from_db()
    assert call.status == CallStatus.FORWARDED
    assert call.outcome == Call.Outcome.UNKNOWN


@pytest.mark.django_db(transaction=True)
def test_a_gate_killed_while_the_tool_runs_gives_no_second_run_after_restart(
    live_server, docs, web, tmp_path, settings
):
    make_agent()
    person("requester")
    slow = Tool.objects.create(server="docs", name="slow", arguments=OPEN)
    decider = person("decider", slow)
    reststroke_url = live_server.url + "/reststroke/"
    outcomes = []

    def come_back(url, handle):
        try:
            outcomes.append(
                agent_call(url, "reststroke-answer", {"handle": handle}, KEY_META)
            )
        except Exception as error:  # noqa: BLE001
            outcomes.append(error)

    with running_gate(
        tmp_path, reststroke_url, docs, web, name="first", crash=True
    ) as url:
        handle = pending_handle(agent_call(url, "docs_slow", {}, META))
        call = Call.objects.get()
        accept(call, decider)
        agent = threading.Thread(target=come_back, args=(url, handle))
        agent.start()
        wait_until(lambda: len(docs.calls) == 1)
    agent.join(timeout=15)

    assert len(outcomes) == 1
    assert not hasattr(outcomes[0], "is_error")
    call.refresh_from_db()
    assert call.status == CallStatus.FORWARDED
    assert call.outcome == ""

    with running_gate(tmp_path, reststroke_url, docs, web, name="second") as url:
        again = agent_call(url, "reststroke-answer", {"handle": handle}, KEY_META)

    assert agent_text(again) == NO_REASON
    assert [call["tool"] for call in docs.calls] == ["slow"]
    settings.RESTSTROKE_OUTCOME_SECONDS = 0
    out = StringIO()
    call_command("expire_calls", stdout=out)
    assert out.getvalue() == UNKNOWN_PASS
    call.refresh_from_db()
    assert call.outcome == Call.Outcome.UNKNOWN


@pytest.mark.django_db(transaction=True)
def test_a_call_that_the_agent_sends_again_after_a_forward_is_a_new_call(
    live_server, docs, web
):
    decider, _ = real_setup()
    session = Session(make_config(live_server.url + "/reststroke/", docs, web))
    first = pending_handle(session.arrive())
    accept(Call.objects.get(), decider)
    assert not session.come_back(first).is_error

    second = pending_handle(session.arrive())

    assert second != first
    assert Call.objects.count() == 2
    assert Call.objects.filter(status=CallStatus.PENDING).count() == 1
    assert len(docs.calls) == 1
