import asyncio
import importlib.util
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from agents import agent_key
from gate_helpers import DOCS_KEY, WEB_KEY
from gate_process import running_gate
from gate_servers import FakeToolServer
from polling import wait_until
from test_gate_forward import real_setup

from reststroke.calls.decisions import decide
from reststroke.models import Call, Decision
from reststroke.statuses import CallStatus

needs_pydantic_ai = pytest.mark.skipif(
    importlib.util.find_spec("pydantic_ai") is None,
    reason="run with `uv run --locked --group example`",
)
# `agents` is the helper of the tests in this process, so the group is told by `openai`.
needs_the_group = pytest.mark.skipif(
    importlib.util.find_spec("openai") is None,
    reason="run with `uv run --locked --group example`",
)

STACKS = Path(__file__).parents[1] / "examples" / "agent_stacks"
RESULT = "found leave on docs"


@pytest.fixture
def gate(live_server, tmp_path):
    """A real gate process in front of a live reststroke and a tool server."""
    with (
        FakeToolServer("docs", DOCS_KEY) as docs,
        FakeToolServer("web", WEB_KEY) as web,
        running_gate(tmp_path, live_server.url + "/reststroke/", docs, web) as url,
    ):
        yield url


def accept_the_waiting_call(decider, outcome=Decision.Outcome.ACCEPTED):
    call = wait_until(Call.objects.filter(status=CallStatus.PENDING).first)
    decide(
        call,
        decider,
        outcome,
        fingerprint=call.compute_fingerprint(),
        reason_code="" if outcome == Decision.Outcome.ACCEPTED else "not_requested",
    )
    return call


def assert_stored(call, session, origin, status=CallStatus.FORWARDED):
    call.refresh_from_db()
    assert call.status == status
    assert call.requester.get_username() == "requester"
    assert (call.session.reference, call.origin_reference) == (session, origin)


@pytest.mark.django_db(transaction=True)
def test_the_fastmcp_recipe_sends_its_meta_and_gets_the_result_after_the_acceptance(
    gate,
):
    from fastmcp_recipe import call_through_the_gate

    decider, _ = real_setup()
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(
            lambda: asyncio.run(
                call_through_the_gate(
                    gate,
                    agent_key("assistant"),
                    "docs_search",
                    {"query": "leave"},
                    requester="requester",
                    session_reference="fastmcp-run1",
                    origin_reference="fastmcp-message1",
                    poll_interval=0.05,
                )
            )
        )
        call = accept_the_waiting_call(decider)
        answer = future.result(timeout=30)

    assert answer == RESULT
    assert_stored(call, "fastmcp-run1", "fastmcp-message1")


@needs_the_group
@pytest.mark.django_db(transaction=True)
def test_the_openai_agents_recipe_sends_its_meta_and_gets_the_result_after_the_acceptance(
    gate, tmp_path
):
    decider, _ = real_setup()
    key_file = tmp_path / "agent.key"
    key_file.write_text(agent_key("assistant") + "\n")
    # No `tests/` on the path of the process: there `agents` is the SDK.
    with subprocess.Popen(
        [
            sys.executable,
            "openai_agents_run.py",
            "--gate-url",
            gate,
            "--agent-key-file",
            key_file,
            "--requester",
            "requester",
        ],
        cwd=STACKS,
        stdout=subprocess.PIPE,
        text=True,
    ) as process:
        call = accept_the_waiting_call(decider)
        out, _ = process.communicate(timeout=60)

    assert process.returncode == 0
    assert out.strip() == RESULT
    assert_stored(call, "openai-run1", "openai-message1")


@needs_pydantic_ai
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    ("outcome", "answer", "status"),
    [
        pytest.param(
            Decision.Outcome.ACCEPTED, RESULT, CallStatus.FORWARDED, id="accepted"
        ),
        pytest.param(
            Decision.Outcome.REFUSED,
            '"answer": "no"',
            CallStatus.REFUSED,
            id="refused",
        ),
    ],
)
def test_the_pydantic_ai_recipe_waits_in_code_and_the_model_makes_two_requests(
    gate, outcome, answer, status
):
    from pydantic_ai_run import run

    decider, _ = real_setup()
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(
            lambda: asyncio.run(run(gate, agent_key("assistant"), "requester"))
        )
        # The hook polls a few times while the call waits; a model that
        # polled would make one request for each come-back.
        time.sleep(0.3)
        call = accept_the_waiting_call(decider, outcome)
        result = future.result(timeout=60)

    assert answer in result.output
    assert result.usage.requests == 2
    assert_stored(call, "pydantic-run1", "pydantic-message1", status)
