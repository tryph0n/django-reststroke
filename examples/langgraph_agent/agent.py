"""A LangGraph agent that goes through the reststroke gate.

The graph is an agent node (the model) and a tools node. The tools node sends
each call to the gate with the fields that the gate requires in ``_meta``. The
MCP tools of LangChain send no ``_meta``, so the node calls the FastMCP client
itself. When a call waits for a person, the node comes back to it by itself,
with no model turn, and gives the model only the final answer.
"""

import asyncio
import json
import logging
import time
from datetime import UTC, datetime
from typing import Any

from fastmcp.client.transports import StreamableHttpTransport
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, ToolMessage
from langgraph.graph import END, START, MessagesState, StateGraph

from langgraph_agent.connection import GateConnection, is_lost
from langgraph_agent.scripted_model import ScriptedChatModel

logger = logging.getLogger(__name__)

ANSWER_TOOL = "reststroke-answer"
META_PREFIX = "io.github.tryph0n.reststroke/"

POLL_INTERVAL_MAX = 60.0
WAIT_LIMIT_MAX = 86400.0

JUSTIFICATION = {
    "type": "string",
    "description": "Why you call this tool, in one sentence.",
}
EVIDENCE = {
    "type": "string",
    "description": "The text, if any, that told you to call this tool.",
}


def model_schema(tool) -> dict[str, Any]:
    """Return the schema that the model sees for a tool of the gate.

    The gate reads the justification and the evidence of a call only from
    ``_meta``, so they are not arguments of the tool. The model writes them as
    two more arguments, and the tools node moves them to ``_meta``. The model
    does not get the come-back tool: the tools node uses it.
    """
    parameters = dict(tool.input_schema)
    properties = {**parameters.get("properties", {})}
    properties.update(justification=JUSTIFICATION, evidence=EVIDENCE)
    parameters["properties"] = properties
    return {
        "name": tool.name,
        "description": tool.description or "",
        "parameters": parameters,
    }


def _text(result) -> str:
    return "".join(block.text for block in result.content if hasattr(block, "text"))


def _bounded(name: str, value: float, high: float) -> float:
    """Return ``value`` if it is above 0 and at most ``high``, else raise."""
    if not 0 < value <= high:
        raise ValueError(f"{name} must be above 0 and at most {high:g}: {value}")
    return value


def poll_interval_value(text: str | float) -> float:
    """Return a poll interval in seconds, above 0 and at most 60."""
    return _bounded("poll_interval", float(text), POLL_INTERVAL_MAX)


def wait_limit_value(text: str | float) -> float:
    """Return a wait limit in seconds, above 0 and at most one day."""
    return _bounded("wait_limit", float(text), WAIT_LIMIT_MAX)


def _pending_body(result) -> dict | None:
    """Return the body of a result that says a person has not decided yet."""
    if not result.is_error:
        return None
    try:
        body = json.loads(_text(result))
    except ValueError:
        return None
    if isinstance(body, dict) and body.get("answer") == "pending":
        return body
    return None


def _seconds_to(deadline: object) -> float | None:
    """Return the seconds until the ISO date ``deadline``, or None if unreadable."""
    try:
        moment = datetime.fromisoformat(str(deadline))
    except ValueError:
        return None
    if moment.tzinfo is None:
        return None
    return (moment - datetime.now(UTC)).total_seconds()


def _stopped(reason: str, handle: str) -> str:
    return json.dumps({"answer": "pending", "stopped": reason, "handle": handle})


async def wait_for_decision(
    connection: GateConnection,
    pending: dict,
    *,
    agent_key: str,
    poll_interval: float,
    wait_limit: float,
) -> str:
    """Come back to a call that waits for a person, with no model turn.

    The program asks with the handle each ``poll_interval`` seconds, on a new
    connection when the last one is lost, until the answer is final, the
    deadline of the handle passes, or ``wait_limit`` seconds pass.

    Returns:
        The text of the final answer, or a JSON text ``{"answer": "pending",
        "stopped": "deadline" | "wait_limit", "handle": ...}``.
    """
    handle = pending.get("handle", "")
    remaining = _seconds_to(pending.get("deadline"))
    reason = "wait_limit"
    if remaining is not None and remaining < wait_limit:
        wait_limit, reason = remaining, "deadline"
    end = time.monotonic() + wait_limit
    while True:
        await asyncio.sleep(max(0.0, min(poll_interval, end - time.monotonic())))
        if time.monotonic() >= end:
            return _stopped(reason, handle)
        try:
            result = await connection.call_tool(
                ANSWER_TOOL,
                {"handle": handle},
                {META_PREFIX + "agent_key": agent_key},
            )
        except Exception as error:
            if not is_lost(error):
                raise
            logger.info("The gate does not answer: asking again with the same handle")
            continue
        if _pending_body(result) is None:
            return _text(result)


def build_graph(
    connection: GateConnection,
    model: BaseChatModel,
    *,
    agent_key: str,
    requester: str,
    run_id: str,
    poll_interval: float,
    wait_limit: float,
    schemas: list[dict[str, Any]],
):
    """Return the compiled graph of the agent, over a connection to the gate."""
    bound = model.bind_tools(schemas)
    session_reference = f"langgraph-{run_id}"

    async def agent(state: MessagesState) -> dict:
        return {"messages": [await bound.ainvoke(state["messages"])]}

    async def tools(state: MessagesState) -> dict:
        answers = []
        for call in state["messages"][-1].tool_calls:
            arguments = dict(call["args"])
            fields = {
                "agent_key": agent_key,
                "requester": requester,
                "session_reference": session_reference,
                "origin_reference": f"{session_reference}-{call['id']}",
            }
            for field in ("justification", "evidence"):
                if value := arguments.pop(field, ""):
                    fields[field] = value
            result = await connection.call_tool(
                call["name"],
                arguments,
                {META_PREFIX + name: value for name, value in fields.items()},
            )
            text = _text(result)
            if pending := _pending_body(result):
                text = await wait_for_decision(
                    connection,
                    pending,
                    agent_key=agent_key,
                    poll_interval=poll_interval,
                    wait_limit=wait_limit,
                )
            answers.append(
                ToolMessage(text, name=call["name"], tool_call_id=call["id"])
            )
        return {"messages": answers}

    def route(state: MessagesState) -> str:
        return "tools" if state["messages"][-1].tool_calls else END

    graph = StateGraph(MessagesState)
    graph.add_node("agent", agent)
    graph.add_node("tools", tools)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", route, ["tools", END])
    graph.add_edge("tools", "agent")
    return graph.compile()


async def run_agent(
    gate: str | Any,
    *,
    agent_key: str,
    requester: str,
    run_id: str,
    request: str = "The customer complains about a late delivery: propose a credit note.",
    model: BaseChatModel | None = None,
    poll_interval: float = 2.0,
    wait_limit: float = 600.0,
    recursion_limit: int = 200,
) -> list[BaseMessage]:
    """Run the agent once and return the messages of the conversation.

    Args:
        gate: The URL of the gate, or a FastMCP server in the same process.
        agent_key: The key of the agent, sent as its bearer token and in each ``_meta``.
        requester: The person for whom the agent acts.
        run_id: Names the session; each call of the run gets its own origin reference.
        request: The message of the person.
        model: The chat model; the scripted model by default.
        poll_interval: Seconds between two come-backs to a call that waits, above
            0 and at most 60.
        wait_limit: The most seconds to wait for one call, above 0 and at most
            one day. The wait also ends at the deadline of the handle.
        recursion_limit: The most steps of the graph. A wait is one step.

    Raises:
        ValueError: ``poll_interval`` or ``wait_limit`` is out of its range.
    """
    poll_interval = poll_interval_value(poll_interval)
    wait_limit = wait_limit_value(wait_limit)
    transport = gate
    if isinstance(gate, str):
        transport = StreamableHttpTransport(gate, auth=agent_key)
    connection = GateConnection(transport)
    try:
        tools = await connection.list_tools()
        graph = build_graph(
            connection,
            model or ScriptedChatModel(),
            agent_key=agent_key,
            requester=requester,
            run_id=run_id,
            poll_interval=poll_interval,
            wait_limit=wait_limit,
            schemas=[model_schema(tool) for tool in tools if tool.name != ANSWER_TOOL],
        )
        state = await graph.ainvoke(
            {"messages": [HumanMessage(request)]},
            {"recursion_limit": recursion_limit},
        )
    finally:
        await connection.close()
    return state["messages"]
