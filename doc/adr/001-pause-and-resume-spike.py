"""Evidence for ADR-001: an agent pauses in one process and resumes in another.

A throwaway spike, kept as the evidence of 001-pause-and-resume.md, last run
with pydantic-ai-slim 2.68.0 and Django 6.1.3 (uv.lock). When the bound of
pydantic-ai-slim in pyproject.toml changes, run it again, fix it if needed, and
update the output that the ADR quotes. A FunctionModel plays the model, so no
model provider is called. The state goes through the database of compose.yaml,
in a table that the script creates and drops. pydantic-ai-slim is in the group
spikes, so the command asks for it:
    cp .env.example .env
    docker compose up -d --wait db
    uv run --locked --group spikes --env-file .env python doc/adr/001-pause-and-resume-spike.py
"""

import json
import os
import subprocess
import sys

import psycopg
from django.conf import settings
from django.db import connections
from django.db.models import JSONField
from pydantic_ai import (
    Agent,
    CallDeferred,
    Conversation,
    ConversationTypeAdapter,
    DeferredToolRequests,
    Tool,
    ToolApproved,
    ToolFailed,
    UserError,
    models,
)
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

models.ALLOW_MODEL_REQUESTS = False

TABLE = "adr001_spike_state"
# The model makes both calls in one response: one turn with two requests.
CALLS = {
    "call-1": {"record_id": 1, "value": "a"},
    "call-2": {"record_id": 2, "value": "b"},
}
OVERRIDE = {"record_id": 2, "value": "changed after the approval"}

# What happened in this process: the tool results that each model request
# carried, and each run of the tool function.
model_requests: list[list[str]] = []
tool_runs: list[dict] = []


def fake_model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    returns = [part for part in messages[-1].parts if isinstance(part, ToolReturnPart)]
    model_requests.append([part.tool_call_id for part in returns])
    if returns:
        answer = "; ".join(f"{part.tool_call_id}: {part.content}" for part in returns)
        return ModelResponse(parts=[TextPart(answer)])
    return ModelResponse(
        parts=[
            ToolCallPart("change_record", args, tool_call_id=call_id)
            for call_id, args in CALLS.items()
        ]
    )


def change_record_deferred(record_id: int, value: str) -> str:
    """Change the value of a record."""
    tool_runs.append({"record_id": record_id, "value": value})
    # Only asks: the action runs outside the agent, and its result comes back.
    raise CallDeferred


def change_record_approval(record_id: int, value: str) -> str:
    """Change the value of a record."""
    # The action itself: the agent runs it when it resumes after the approval.
    tool_runs.append({"record_id": record_id, "value": value})
    return f"record {record_id} set to {value}"


AGENTS = {
    "deferred": Agent(
        FunctionModel(fake_model),
        output_type=[str, DeferredToolRequests],
        tools=[Tool(change_record_deferred, name="change_record")],
    ),
    "approval": Agent(
        FunctionModel(fake_model),
        output_type=[str, DeferredToolRequests],
        tools=[
            Tool(change_record_approval, name="change_record", requires_approval=True)
        ],
    ),
}


def connect() -> psycopg.Connection:
    # The defaults of demo/config/settings.py.
    return psycopg.connect(
        host=os.environ.get("POSTGRES_HOST", "localhost"),
        dbname=os.environ.get("POSTGRES_DB", "reststroke"),
        user=os.environ.get("POSTGRES_USER", "reststroke"),
        password=os.environ.get("POSTGRES_PASSWORD", ""),
    )


def pause(mode: str) -> dict:
    result = AGENTS[mode].run_sync("Change records 1 and 2.")
    requests = result.output
    assert isinstance(requests, DeferredToolRequests)
    # Text, not jsonb: see check_jsonb.
    state = ConversationTypeAdapter.dump_json(result.conversation).decode()
    with connect() as conn:
        conn.execute(
            f"INSERT INTO {TABLE} (id, state) VALUES (%s, %s)",
            (result.conversation_id, state),
        )
    return {
        "conversation_id": result.conversation_id,
        "calls": [call.tool_call_id for call in requests.calls],
        "approvals": [call.tool_call_id for call in requests.approvals],
    }


def resume(mode: str, conversation_id: str, partial: bool) -> dict:
    with connect() as conn:
        (state,) = conn.execute(
            f"SELECT state FROM {TABLE} WHERE id = %s", (conversation_id,)
        ).fetchone()
    conversation = ConversationTypeAdapter.validate_json(state)
    requests = conversation.deferred_tool_requests
    if mode == "deferred":
        # The results of the actions, from outside the agent: one action ran,
        # the other was rejected.
        calls = {"call-1": "done", "call-2": ToolFailed("rejected by the approver")}
        approvals = {}
    else:
        calls = {}
        approvals = {"call-1": True, "call-2": ToolApproved(override_args=OVERRIDE)}
    if partial:
        # An answer for the first call of the turn only.
        calls.pop("call-2", None)
        approvals.pop("call-2", None)
    results = requests.build_results(calls=calls, approvals=approvals)
    try:
        result = AGENTS[mode].run_sync(
            conversation=conversation, deferred_tool_results=results
        )
    except UserError as error:
        return {"error": str(error)}
    return {
        "output": str(result.output),
        "waiting": result.conversation.deferred_tool_requests is not None,
    }


def run_process(*args: str) -> dict:
    completed = subprocess.run(
        [sys.executable, __file__, *args],
        # stderr stays visible: a failure shows the traceback of the child.
        stdout=subprocess.PIPE,
        text=True,
        check=True,
        env={**os.environ, "PYDANTIC_AI_NO_BANNER": "1"},
    )
    report = json.loads(completed.stdout.splitlines()[-1])
    print(*args[:2], *args[3:], json.dumps(report))
    return report


def json_field_value(value: dict) -> object:
    # What Django sends to PostgreSQL to save this value in a JSONField. No
    # connection opens: preparing the value needs only the backend.
    settings.configure(
        DATABASES={"default": {"ENGINE": "django.db.backends.postgresql"}}
    )
    field, connection = JSONField(), connections["default"]
    assert field.db_type(connection) == "jsonb"
    return field.get_db_prep_save(value, connection)


def check_jsonb() -> dict[str, str]:
    # Each value holds U+0000 in one place only: text takes it, jsonb refuses it.
    nul = "a\x00b"
    args = {"record_id": 1, "value": nul}
    messages = {
        "user prompt": ModelRequest.user_text_prompt(nul),
        "tool arguments": ModelResponse(parts=[ToolCallPart("change_record", args)]),
        "tool result": ModelRequest(parts=[ToolReturnPart("change_record", nul)]),
        "model answer": ModelResponse(parts=[TextPart(nul)]),
    }
    values: dict[str, object] = {}
    for label, message in messages.items():
        conversation = Conversation(messages=[message])
        values[label] = ConversationTypeAdapter.dump_json(conversation).decode()
    values["tool arguments in a JSONField"] = json_field_value(args)
    errors = {}
    with connect() as conn:
        for label, value in values.items():
            if isinstance(value, str):
                conn.execute("SELECT %s::text", (value,))
            try:
                with conn.transaction():
                    conn.execute("SELECT %s::jsonb", (value,))
            except psycopg.errors.UntranslatableCharacter as error:
                errors[label] = str(error).splitlines()[0]
            else:
                raise AssertionError(f"jsonb accepted U+0000 in the {label}")
    return errors


def same_runs(actual: list[dict], expected: list[dict]) -> bool:
    """Compares tool runs without their order.

    The model calls the tools in one response and Pydantic AI runs them at the
    same time: they start in order but can end in either order. A run that is
    missing, doubled or different still makes the comparison false.
    """
    return sorted(json.dumps(run, sort_keys=True) for run in actual) == sorted(
        json.dumps(run, sort_keys=True) for run in expected
    )


def main() -> None:
    with connect() as conn:
        conn.execute(f"DROP TABLE IF EXISTS {TABLE}")
        conn.execute(f"CREATE TABLE {TABLE} (id text PRIMARY KEY, state text NOT NULL)")
    try:
        # CallDeferred: the tool only asks.
        paused = run_process("pause", "deferred")
        conversation_id = paused["conversation_id"]
        assert paused["calls"] == list(CALLS)
        assert paused["model_requests"] == [[]]
        assert same_runs(paused["tool_runs"], list(CALLS.values()))
        resumed = run_process("resume", "deferred", conversation_id)
        assert resumed["pid"] != paused["pid"]
        assert resumed["model_requests"] == [list(CALLS)]
        assert resumed["tool_runs"] == []
        assert not resumed["waiting"]
        partial = run_process("resume", "deferred", conversation_id, "partial")
        assert "all deferred tool calls" in partial["error"]
        assert partial["model_requests"] == []
        again = run_process("resume", "deferred", conversation_id)
        assert again["tool_runs"] == []
        assert again["model_requests"] == [list(CALLS)]

        # requires_approval=True: the approval built into the framework.
        paused = run_process("pause", "approval")
        conversation_id = paused["conversation_id"]
        assert paused["approvals"] == list(CALLS)
        assert paused["tool_runs"] == []
        partial = run_process("resume", "approval", conversation_id, "partial")
        assert "all deferred tool calls" in partial["error"]
        assert partial["tool_runs"] == []
        for _ in range(2):
            resumed = run_process("resume", "approval", conversation_id)
            assert same_runs(resumed["tool_runs"], [CALLS["call-1"], OVERRIDE])
    finally:
        with connect() as conn:
            conn.execute(f"DROP TABLE {TABLE}")
    for label, error in check_jsonb().items():
        print(f"jsonb, U+0000 in the {label}: {error}")
    print("All checks passed.")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        main()
    else:
        command, mode, *rest = sys.argv[1:]
        if command == "pause":
            report = pause(mode)
        else:
            report = resume(mode, rest[0], partial=rest[1:] == ["partial"])
        report |= {
            "pid": os.getpid(),
            "model_requests": model_requests,
            "tool_runs": tool_runs,
        }
        print(json.dumps(report))
