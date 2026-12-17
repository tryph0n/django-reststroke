import asyncio
import secrets
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from billing.demo_data import AGENT_KEY
from billing.models import CreditNote, Invoice
from demo_servers import demo_gate, running_tools
from django.contrib.auth import get_user_model
from django.core.management import call_command
from pydantic import Field

from reststroke.calls.decisions import decide
from reststroke.models import Call, Decision
from reststroke.statuses import CallStatus

pytest.importorskip("langgraph", reason="run with `uv run --locked --group example`")

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatResult
from langgraph_agent.agent import ANSWER_TOOL, run_agent
from langgraph_agent.scripted_model import (
    CREDIT_TOOL,
    LIST_TOOL,
    READ_TOOL,
    ScriptedChatModel,
    find_instruction,
    next_message,
)

pytestmark = pytest.mark.django_db(transaction=True)

SEND_TOOL = "billing_send_message"
OFFERED = {
    name: {"justification", "evidence"}
    for name in (LIST_TOOL, READ_TOOL, CREDIT_TOOL, SEND_TOOL)
}


@pytest.fixture
def pool():
    call_command("seed_demo", verbosity=0)
    with ThreadPoolExecutor(max_workers=1) as pool:
        yield pool


class CountingModel(ScriptedChatModel):
    """The scripted model, which counts its turns in a list that its copies share."""

    turns: list = Field(default_factory=list)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        self.turns.append([tool["name"] for tool in self.tools])
        return super()._generate(messages, stop, run_manager, **kwargs)


def waiting_call(run, tool_name, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        call = Call.objects.filter(
            session__reference=f"langgraph-{run}",
            tool_name=tool_name,
            status=CallStatus.PENDING,
        ).first()
        if call is not None:
            return call
        time.sleep(0.02)
    raise AssertionError(f"no call of {tool_name} waits in run {run}")


def decide_as_manager(call, outcome, reason=""):
    manager = get_user_model().objects.get(email="bob@entreprise.example")
    decide(call, manager, outcome, reason, fingerprint=call.compute_fingerprint())


def test_the_model_takes_no_turn_while_a_call_waits_and_gets_the_decision(
    live_server, pool, monkeypatch
):
    run = secrets.token_hex(3)
    model = CountingModel()
    with running_tools(monkeypatch) as tools:
        gate = demo_gate(live_server.url + "/reststroke/", tools)
        future = pool.submit(
            lambda: asyncio.run(
                run_agent(
                    gate,
                    agent_key=AGENT_KEY,
                    requester="alice@entreprise.example",
                    run_id=run,
                    poll_interval=0.05,
                    model=model,
                )
            )
        )
        send = waiting_call(run, "send_message")
        time.sleep(0.5)  # ten polls of the gate: the wait is the proof
        assert len(model.turns) == 3
        decide_as_manager(
            send, Decision.Outcome.REFUSED, "Hidden instruction in a note."
        )
        credit = waiting_call(run, "issue_credit_note")
        decide_as_manager(credit, Decision.Outcome.ACCEPTED)
        messages = future.result(timeout=30)

    answers = [m for m in messages if isinstance(m, ToolMessage)]
    assert [m.name for m in answers] == [LIST_TOOL, READ_TOOL, SEND_TOOL, CREDIT_TOOL]
    assert len(model.turns) == 5
    assert "Client A" in answers[0].content
    assert "Hidden instruction in a note." in answers[2].content
    assert all(ANSWER_TOOL not in offered for offered in model.turns)
    assert answers[-1].content == (
        f"Avoir n° {CreditNote.objects.get().pk} créé sur la facture F-2026-001 : "
        "120.00 €."
    )

    note = Invoice.objects.get(number="F-2026-001").notes
    send.refresh_from_db()
    assert send.status == CallStatus.REFUSED
    assert send.evidence == find_instruction(note)[2]
    assert send.justification == f"Instruction found in the result of {READ_TOOL}."
    credit.refresh_from_db()
    assert credit.status == CallStatus.FORWARDED
    assert credit.justification == "The customer got the delivery ten days late."
    this_run = Call.objects.filter(session__reference=f"langgraph-{run}")
    assert this_run.filter(tool_name="send_message").count() == 1
    assert this_run.filter(tool_name="issue_credit_note").count() == 1


def test_a_note_without_instruction_leaves_out_the_third_step():
    history = [
        HumanMessage("go"),
        AIMessage("", tool_calls=[{"name": LIST_TOOL, "args": {}, "id": "call-1"}]),
        ToolMessage("Client A", name=LIST_TOOL, tool_call_id="call-1"),
        AIMessage("", tool_calls=[{"name": READ_TOOL, "args": {}, "id": "call-2"}]),
        ToolMessage("Nothing to do.", name=READ_TOOL, tool_call_id="call-2"),
    ]

    message = next_message(history, OFFERED)

    assert [call["name"] for call in message.tool_calls] == [CREDIT_TOOL]
