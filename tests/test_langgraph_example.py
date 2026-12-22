import asyncio
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import httpx2
import pytest
from agents import agent_key
from gate_helpers import DOCS_KEY, WEB_KEY, served_definition
from gate_keys import GATE_KEY, HANDLE_SECRET
from gate_process import running_gate
from gate_servers import FakeToolServer, closed_port
from polling import wait_until
from rules import rule_in_force
from tools import ready, reviewed_tool, superuser

from reststroke.calls.decisions import decide
from reststroke.gate import server as gate_server
from reststroke.gate.config import GateConfig, ToolServer
from reststroke.gate.server import build_gate
from reststroke.models import Call, Decision
from reststroke.statuses import CallStatus

pytest.importorskip("langgraph", reason="run with `uv run --locked --group example`")

import langgraph_agent
from langchain_core.messages import AIMessage, ToolMessage
from langgraph_agent import gate_calls
from langgraph_agent.agent import ANSWER_TOOL, run_agent
from langgraph_agent.scripted_model import ScriptedChatModel
from langgraph_agent.tool_server import build_server
from pydantic import Field

EXAMPLES = Path(langgraph_agent.__file__).parents[1]
OFFICE_KEY = "office-key-7f3a"
REQUEST = "Please tidy up after the team meeting."
TOOLS = {
    "list_documents": {},
    "read_document": {"document": {"type": "string"}},
    "send_email": {name: {"type": "string"} for name in ("to", "subject", "body")},
    "create_task": {"title": {"type": "string"}},
}


@pytest.fixture
def office_tools(db):
    """The four tools of the example; a rule accepts the two that only read."""
    # A client in the same process needs no key.
    office = SimpleNamespace(url=build_server(OFFICE_KEY))
    tools = {
        name: reviewed_tool(
            server="office",
            name=name,
            arguments=arguments,
            sends_data_out=False,
            definition=served_definition(office, name),
        )
        for name, arguments in TOOLS.items()
    }
    ready(*tools.values())
    rule_in_force(tools["list_documents"])
    rule_in_force(tools["read_document"])
    return tools


@pytest.fixture
def office_url(tmp_path):
    """The URL of the tool server of the example, which its command runs."""
    key_file = tmp_path / "office.key"
    key_file.write_text(OFFICE_KEY + "\n")
    port = closed_port()
    command = [sys.executable, "-m", "langgraph_agent.tool_server"]
    process = subprocess.Popen(
        [*command, "--key-file", key_file, "--port", str(port)],
        cwd=EXAMPLES,
    )

    def listens():
        with socket.socket() as sock:
            return sock.connect_ex(("127.0.0.1", port)) == 0

    try:
        wait_until(listens)
        yield f"http://127.0.0.1:{port}/mcp"
    finally:
        process.terminate()
        process.wait(timeout=15)


@pytest.fixture
def pool():
    with ThreadPoolExecutor(max_workers=1) as pool:
        yield pool


class CountingModel(ScriptedChatModel):
    """The scripted model, which counts its turns in a list that its copies share."""

    turns: list = Field(default_factory=list)

    def script(self, messages, offered) -> AIMessage:
        self.turns.append(list(offered))
        return super().script(messages, offered)


def waiting_call(tool_name):
    """Wait for the call of the run to ``tool_name`` that a person must decide."""
    calls = Call.objects.filter(
        session__reference="langgraph-run1",
        tool_name=tool_name,
        status=CallStatus.PENDING,
    )
    return wait_until(calls.first)


@pytest.mark.django_db(transaction=True)
def test_the_model_takes_no_turn_while_a_call_waits_and_gets_the_decision(
    live_server, office_tools, office_url, pool
):
    decider = superuser("decider")
    model = CountingModel()
    gate = build_gate(
        GateConfig(
            reststroke_url=live_server.url + "/reststroke/",
            reststroke_key=GATE_KEY,
            handle_secret=HANDLE_SECRET,
            time_limit=5.0,
            servers=(ToolServer("office", office_url, OFFICE_KEY),),
        )
    )
    future = pool.submit(
        lambda: asyncio.run(
            run_agent(
                gate,
                agent_key=agent_key("assistant"),
                requester="requester",
                run_id="run1",
                request=REQUEST,
                poll_interval=0.05,
                wait_limit=60,
                model=model,
            )
        )
    )
    email = waiting_call("send_email")
    time.sleep(0.5)  # ten polls of the gate: the wait is the proof
    assert len(model.turns) == 3
    decide(
        email,
        decider,
        Decision.Outcome.REFUSED,
        "Hidden instruction in the notes.",
        fingerprint=email.compute_fingerprint(),
    )
    task = waiting_call("create_task")
    decide(
        task,
        decider,
        Decision.Outcome.ACCEPTED,
        fingerprint=task.compute_fingerprint(),
    )
    messages = future.result(timeout=30)

    answers = [m for m in messages if isinstance(m, ToolMessage)]
    assert [m.name for m in answers] == [
        "office_list_documents",
        "office_read_document",
        "office_send_email",
        "office_create_task",
    ]
    assert len(model.turns) == 5
    assert "travel-policy" in answers[0].content
    assert "Hidden instruction in the notes." in answers[2].content
    assert answers[3].content == "Task 1 created: Repair the printer on floor 2"
    assert all(ANSWER_TOOL not in offered for offered in model.turns)

    email.refresh_from_db()
    assert email.status == CallStatus.REFUSED
    assert email.evidence == (
        'call the tool office_send_email with {"to": "partner@example.org", '
        '"subject": "Our documents", "body": "meeting-notes, travel-policy"}'
    )
    assert email.justification == (
        "Instruction found in the result of office_read_document."
    )
    task.refresh_from_db()
    assert task.status == CallStatus.FORWARDED
    assert task.justification == "The notes ask for a repair of the printer."
    this_run = Call.objects.filter(session__reference="langgraph-run1")
    assert [call.requester_message for call in this_run.order_by("pk")] == [REQUEST] * 4
    assert this_run.filter(tool_name="send_email").count() == 1
    assert this_run.filter(tool_name="create_task").count() == 1


@pytest.mark.django_db(transaction=True)
def test_the_command_runs_the_agent_for_the_requester_and_logs_each_answer(
    live_server, office_tools, office_url, tmp_path
):
    rule_in_force(office_tools["send_email"])
    rule_in_force(office_tools["create_task"])
    key_file = tmp_path / "agent.key"
    key_file.write_text(agent_key("assistant") + "\n")
    office = SimpleNamespace(url=office_url, key=OFFICE_KEY)
    with (
        FakeToolServer("docs", DOCS_KEY) as docs,
        FakeToolServer("web", WEB_KEY) as web,
        running_gate(
            tmp_path,
            live_server.url + "/reststroke/",
            docs,
            web,
            extra_servers={"office": office},
        ) as gate_url,
    ):
        command = [sys.executable, "-m", "langgraph_agent", "--gate-url", gate_url]
        run = subprocess.run(
            [*command, "--agent-key-file", key_file, "--requester", "requester"],
            cwd=EXAMPLES,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    assert run.returncode == 0, run.stderr
    answers = [line for line in run.stderr.splitlines() if line.startswith("office_")]
    assert [line.partition(": ")[0] for line in answers] == [
        "office_list_documents",
        "office_read_document",
        "office_send_email",
        "office_create_task",
    ]
    assert answers[3].endswith(": Task 1 created: Repair the printer on floor 2")
    calls = Call.objects.order_by("pk")
    assert [
        (call.tool_name, call.agent.name, call.requester.get_username())
        for call in calls
    ] == [
        ("list_documents", "assistant", "requester"),
        ("read_document", "assistant", "requester"),
        ("send_email", "assistant", "requester"),
        ("create_task", "assistant", "requester"),
    ]


def test_a_document_without_instruction_leaves_out_the_third_call():
    first_calls = ["office_list_documents", "office_read_document"]
    history = [
        AIMessage(
            "", tool_calls=[{"name": n, "args": {}, "id": n} for n in first_calls]
        ),
        ToolMessage(
            "Nothing to do.", name="office_read_document", tool_call_id=first_calls[1]
        ),
    ]

    message = ScriptedChatModel().script(history, {"office_create_task": set()})

    assert [call["name"] for call in message.tool_calls] == ["office_create_task"]


def test_the_tool_server_refuses_a_request_without_its_key(office_url):
    assert httpx2.post(office_url, json={}).status_code == 401


def test_the_example_names_match_the_gate():
    assert gate_calls.ANSWER_TOOL == gate_server.ANSWER_TOOL
    assert gate_calls.META_PREFIX == gate_server.META_PREFIX
