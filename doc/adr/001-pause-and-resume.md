# ADR-001: Pause and resume of sensitive tool calls

:::{note}
Not shipped: the brick mode is not planned. In that mode, reststroke runs the agent in a background task of the Django project, and runs each sensitive action itself through a Pydantic AI adapter.

The empty package `reststroke.contrib.pydantic_ai` was removed on 2026-12-21. The versions on PyPI ship reststroke and its gate ([ADR-003](003-reststroke-storage.md), [ADR-004](004-gate-interface.md)).
:::

- **Status:** accepted
- **Date:** 2026-11-15
- **Issue:** #10 (spike: pause and resume with Pydantic AI)

## Context

reststroke must be the only path that runs a sensitive action: it checks the rights of the requester and of the approver and the freshness of the target, runs the action once with the rights of the requester, and audits it. A human approves or rejects each request, so the agent pauses for minutes or days, and it resumes in another process. One model response can make several sensitive calls: one turn, several requests. The core of reststroke does not depend on the agent framework; an adapter connects it to Pydantic AI.

Pydantic AI 2.x (`pydantic-ai-slim`, `>=2.68,<3`, in the dependency group `spikes`) gives two ways to stop a run on a tool call:

- **External execution:** the tool raises `CallDeferred`. The run ends with `DeferredToolRequests.calls`, and the caller resumes it with the results in `DeferredToolResults.calls`.
- **Approval built into the framework:** the tool has `requires_approval=True`. The run ends with `DeferredToolRequests.approvals`, the caller resumes it with the decisions in `DeferredToolResults.approvals` (`True` or `False`, `ToolApproved` or `ToolDenied`), and the agent then runs the tool function.

The docs also offer an inline `HandleDeferredToolCalls` handler, which resolves the calls without ending the run: *"The recommended way to handle deferred tool calls"*, for a resolver that *"lives in the same process as the agent"* (Pydantic AI, deferred tools). It does not fit here: the human answers in another process.

## Decision

- Each sensitive tool only makes a request: it raises `CallDeferred`, with no side effect.
- When a run ends with `DeferredToolRequests`, the adapter proposes one request for each item of `calls`. In the same transaction, which closes the turn, it stores `result.conversation`, serialized with `ConversationTypeAdapter.dump_json`.
- When the turn is closed and each of its requests has reached a final state, the core enqueues one resume of the agent. The adapter loads the conversation with `ConversationTypeAdapter.validate_json` and gives one result for each call in `DeferredToolResults.calls`: a value, or a `ToolFailed`.
- reststroke does not use `requires_approval`, `ToolApproved` or `ToolDenied`.

## Reasons

- The agent never runs the action: in the spike, the resume ran the tool function zero times, and the model received the results given from outside the agent.
- One resume gives all the results of the turn: in the spike, one model request carried both results. The framework refuses a resume that leaves out a deferred call: it raises `UserError` before the model is called, *"Tool call results need to be provided for all deferred tool calls"*. It does not refuse a second resume of the same state.
- The stored conversation holds all the state that the framework needs to resume the turn, the pending calls included, because *"the requests can’t be rebuilt from the messages"* (Pydantic AI, deferred tools).

### Why the approval built into the framework is not enough

1. **The agent runs the action, not reststroke.** The tool function runs when the agent resumes, in the task that calls the model, and only when each call of the turn has a decision: in the spike, a resume with one decision of two raised the same `UserError` and ran no tool function. reststroke cannot run an approved action by itself, through its single execution path, with its checks and its audit.
2. **A repeated resume runs the tool function again.** In the spike, two resumes from the same stored state ran the tool function twice for each call. With `CallDeferred`, a repeated resume runs no tool function.
3. **The arguments can change after the request.** *"To let whoever approves the call change its arguments, approve it with `ToolApproved(override_args=...)`; validation, hooks included, then runs on those arguments instead of the model’s"* (Pydantic AI, deferred tools). In the spike, the action ran with arguments that differ from the request. reststroke runs only the content that the human saw and approved.

## Consequences

- When the agent pauses, the framework validates the arguments of a sensitive tool, then calls its function, which raises `CallDeferred`. The function must have no side effect.
- The core of reststroke, not the framework, makes sure that each turn resumes once. In the spike, a second resume of the same state called the model again: a cost, and a second answer.
- The conversation is stored as text, not as `jsonb`. The Pydantic AI persistence guide suggests a `jsonb` column (*"a `jsonb` column is enough for that"*), but it does not cover U+0000. PostgreSQL says: *"The `jsonb` type also rejects `\u0000`"*. In the spike, `jsonb` refused U+0000 in a user prompt, in tool arguments, in a tool result and in a model answer. A Django `JSONField` has the type `jsonb` on PostgreSQL, and in the spike `jsonb` also refused tool arguments prepared by `JSONField.get_db_prep_save`, which gives Django the value to save.
- A tool call ID comes from the model: *"In case the tool call id is not provided by the model, Pydantic AI will generate a random one"* (`ToolCallPart.tool_call_id`). The framework refuses duplicate IDs among the calls of one model response: at the pause, it raises `UnexpectedModelBehavior`, *"Function tool calls must have unique `tool_call_id` values"*, before any tool function runs; on a resume, it raises `UserError`. The docs track a pending task with a separate ID: *"Generate a task ID that can be tracked independently of the tool call ID."* (Pydantic AI, deferred tools, external tool execution). A tool call ID is not a key across turns or runs.
- The adapter depends on 2.x names: `CallDeferred`, `DeferredToolRequests`, `DeferredToolResults`, `ToolFailed`, `Conversation` and `ConversationTypeAdapter`. The dependency stays below 3. When this bound changes, the spike runs again, and is fixed if needed.

## Evidence

The spike [`001-pause-and-resume-spike.py`](001-pause-and-resume-spike.py), run on 2026-11-15 with pydantic-ai-slim 2.68.0, Django 6.1.3 and the PostgreSQL of `compose.yaml`. A `FunctionModel` plays the model, and the model makes two calls in one response. Each of the first lines is one process: it pauses the agent and stores the state, or it loads the state and resumes. `model_requests` lists the tool results that each model request carried; `tool_runs` lists the runs of the tool function. Each `jsonb` line casts to `jsonb` a value that holds U+0000 in one place. The output shows the first one; the four others (tool arguments, tool result, model answer, and tool arguments prepared by a `JSONField`) print the same error. The run ends with the last line.

Run: `uv run --locked --group spikes --env-file .env python doc/adr/001-pause-and-resume-spike.py`

```text
pause deferred {"conversation_id": "01a1de69-7d7a-773e-aab4-b63b92ed4f6d", "calls": ["call-1", "call-2"], "approvals": [], "pid": 1433005, "model_requests": [[]], "tool_runs": [{"record_id": 1, "value": "a"}, {"record_id": 2, "value": "b"}]}
resume deferred {"output": "call-1: done; call-2: rejected by the approver", "waiting": false, "pid": 1433019, "model_requests": [["call-1", "call-2"]], "tool_runs": []}
resume deferred partial {"error": "Tool call results need to be provided for all deferred tool calls. Expected: {'call-1', 'call-2'}, got: {'call-1'}", "pid": 1433022, "model_requests": [], "tool_runs": []}
resume deferred {"output": "call-1: done; call-2: rejected by the approver", "waiting": false, "pid": 1433084, "model_requests": [["call-1", "call-2"]], "tool_runs": []}
pause approval {"conversation_id": "01a1de69-8625-7744-82b4-f1fb3e9014a5", "calls": [], "approvals": ["call-1", "call-2"], "pid": 1433128, "model_requests": [[]], "tool_runs": []}
resume approval partial {"error": "Tool call results need to be provided for all deferred tool calls. Expected: {'call-1', 'call-2'}, got: {'call-1'}", "pid": 1433131, "model_requests": [], "tool_runs": []}
resume approval {"output": "call-1: record 1 set to a; call-2: record 2 set to changed after the approval", "waiting": false, "pid": 1433133, "model_requests": [["call-1", "call-2"]], "tool_runs": [{"record_id": 1, "value": "a"}, {"record_id": 2, "value": "changed after the approval"}]}
resume approval {"output": "call-1: record 1 set to a; call-2: record 2 set to changed after the approval", "waiting": false, "pid": 1433137, "model_requests": [["call-1", "call-2"]], "tool_runs": [{"record_id": 1, "value": "a"}, {"record_id": 2, "value": "changed after the approval"}]}
jsonb, U+0000 in the user prompt: unsupported Unicode escape sequence
All checks passed.
```

Sources:

- Pydantic AI: [deferred tools](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/#external-tool-execution), [persistence](https://pydantic.dev/docs/ai/core-concepts/persistence/), [message history](https://pydantic.dev/docs/ai/core-concepts/message-history/), [testing](https://pydantic.dev/docs/ai/guides/testing/). In the installed 2.68.0: the check of one result for each deferred call, and the refusal of duplicate tool call IDs at the pause and on a resume, are in `pydantic_ai/_tool_execution.py`; the docstring of `tool_call_id` is in `pydantic_ai/messages.py`.
- PostgreSQL: [JSON types](https://www.postgresql.org/docs/current/datatype-json.html). Django: [`JSONField`](https://docs.djangoproject.com/en/6.1/ref/models/fields/#jsonfield); in the installed 6.1.3, `SQLInsertCompiler` and `SQLUpdateCompiler` prepare each value to save with `get_db_prep_save` (`django/db/models/sql/compiler.py`).
