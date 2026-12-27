# Connect an agent framework to the gate

An agent program sends each call through the {term}`gate` with the fields of [step 9 of "Run the gate and add an agent"](gate-and-agent.md#9-set-up-the-agent-program) in the `_meta` of the call, and comes back with `reststroke-answer` while a person has not decided. This page gives one short recipe for each of three stacks. Each recipe is a file of `examples/agent_stacks/` that a test runs against a real gate and a live reststroke (`tests/test_agent_stacks.py`): the stored call holds the requester and the references of the `_meta`, and after an acceptance the agent gets the result of the tool.

The model runs at its provider. The agent program and the gate run in their own processes, outside Django, which holds the calls and the decisions.

## Before you start

- Steps 1 to 7 of [Run the gate and add an agent](gate-and-agent.md): the gate, an agent with its {term}`agent key`, and its {term}`requesters <requester>`.
- The tool that the agent calls, added to reststroke ([Add a tool](add-a-tool.md)): else the call gets `no_answer`, and no call is stored.
- `django-reststroke[gate]` in the environment of the agent program, and the framework of the recipe (`fastmcp` comes with the extra `gate`; the SDK is the package `openai-agents`, 0.30 or later; Pydantic AI is `pydantic-ai-slim`, 2.68 or later).

## The FastMCP client

`Client.call_tool` takes the `_meta` as its `meta` argument ([Sending Metadata](https://gofastmcp.com/clients/tools#sending-metadata)). The transport sends the agent key as bearer token. A call that waits for a person comes back as a tool error whose text holds `"answer": "pending"` and the handle; the helper `pending_body` of `reststroke.gate.agent_side` ([Public API](../reference/public-api.md)) recognises it, and `wait_for_decision` asks again with the handle until the answer is final. The imports are in `examples/agent_stacks/fastmcp_recipe.py`.

```{literalinclude} ../../examples/agent_stacks/fastmcp_recipe.py
:language: python
:pyobject: call_through_the_gate
```

## The OpenAI Agents SDK

`MCPServerStreamableHttp` takes the bearer header, and its `tool_meta_resolver` ([per-call metadata](https://openai.github.io/openai-agents-python/mcp/#per-call-metadata-with-tool_meta_resolver)) returns the `_meta` of each call. The tool `reststroke-answer` needs only the agent key in its `_meta`, and the resolver gives it the same key. The imports and the `RunInfo` of the run context are in `examples/agent_stacks/openai_agents_recipe.py`.

```{literalinclude} ../../examples/agent_stacks/openai_agents_recipe.py
:language: python
:pyobject: build_gate_server
```

The SDK waits 5 seconds for an answer by default. An answer of the gate waits for reststroke and, on `yes`, for the tool. Set a `tool_time_limit` for each tool server in the gate ([The time limits](../reference/gate-config.md#the-time-limits)), and give `client_session_timeout_seconds` more than four times the `time_limit` of the gate plus its `tool_time_limit` and the 5 seconds that FastMCP waits to close a session (`read_timeout` in the recipe). The SDK lists the tools at each turn, so the gate already has the called tool, and the answer makes one operation toward the tool server: the call. A client that calls with no list before it can make more, each with its own limit and its own close ([`tool_time_limit`](../reference/gate-config.md#tool_time_limit)). With the default, a slower answer ends as a timeout for the agent.

In the SDK, the model does the come-back: when the answer says `pending`, it calls `reststroke-answer` with the handle. The recipe runs with a scripted model, `examples/agent_stacks/openai_agents_run.py`, that does it each 0.1 second. Each come-back is one turn of the model and counts in the `max_turns` of `Runner.run`, 10 by default: a run whose call waits longer ends with `MaxTurnsExceeded`. The recipe run sets `max_turns=300`.

## Pydantic AI

The FastMCP transport of an `MCPToolset` sends the agent key as bearer token (`auth`), and the hook comes back on the same transport. The `process_tool_call` hook ([Tool call customization](https://pydantic.dev/docs/ai/mcp/client/#tool-call-customization)) calls `call_tool(name, tool_args, metadata=...)`: `metadata` is the `_meta` of the request. The imports and the `RunInfo` of the run dependencies are in `examples/agent_stacks/pydantic_ai_recipe.py`.

```{literalinclude} ../../examples/agent_stacks/pydantic_ai_recipe.py
:language: python
:pyobject: build_gate_toolset
```

The gate gives `pending` as a tool error, which `MCPToolset` raises in the hook as `ToolFailed`. The hook does the come-back in code, with the helper of the package: `pending_text_body` recognises the pending answer, and `wait_for_decision` asks again with the handle until the answer is final. The model makes no request while the call waits, so the wait counts nothing against the `request_limit` of the run. A refusal, a wait that ends with no decision (at the deadline of the call, or after `wait_limit`, 600 seconds by default) and the error text of a tool are raised again as `ToolFailed`, and `tool_error_behavior='failed'` gives them to the model as a failed result. After a wait with no decision, that result holds `pending` and the handle: a model that comes back with the handle gets a new wait in code. The default `'retry'` would ask the model to correct a call that it cannot correct.

The recipe runs with a scripted model, `examples/agent_stacks/pydantic_ai_run.py`, that calls the tool once and ends with its result.

## A stack whose client sends no `_meta`

A stack whose MCP client cannot set `_meta`, such as LangChain, calls the helper `send_call` of `reststroke.gate.agent_side` from its tool code, as [the LangGraph example](langgraph-agent.md) does.
