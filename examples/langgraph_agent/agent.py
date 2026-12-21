"""A LangGraph agent that goes through the reststroke gate.

The graph is an agent node (the model) and a tools node. The tools node sends
each call to the gate with the fields that the gate requires in ``_meta``. The
MCP tools of LangChain send no ``_meta``, so the node calls the FastMCP client
itself. When a call waits for a person, the node comes back to it by itself,
with no model turn, and gives the model only the final answer.
"""

from collections.abc import Callable
from typing import Any

from fastmcp.client.transports import StreamableHttpTransport
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, ToolMessage
from langgraph.graph import END, START, MessagesState, StateGraph

from langgraph_agent.connection import GateConnection
from langgraph_agent.gate_calls import (
    ANSWER_TOOL,
    GateAnswer,
    poll_interval_value,
    send_call,
    wait_limit_value,
)
from langgraph_agent.scripted_model import ScriptedChatModel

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


def build_graph(
    connection: GateConnection,
    model: BaseChatModel,
    *,
    agent_key: str,
    requester: str,
    request: str,
    run_id: str,
    poll_interval: float,
    wait_limit: float,
    schemas: list[dict[str, Any]],
    on_answer: Callable[[str, GateAnswer], None] | None = None,
):
    """Return the compiled graph of the agent, over a connection to the gate.

    ``request`` is the message of the person. The ``tools`` node sends it as the
    ``requester_message`` of each call. It comes from the program and not from the
    state of the graph, which also holds text of the model and of the tools.

    ``on_answer(tool, answer)`` runs when a call gets its final answer, so that a
    program can log each step as it ends.
    """
    bound = model.bind_tools(schemas)
    session_reference = f"langgraph-{run_id}"

    async def agent(state: MessagesState) -> dict:
        return {"messages": [await bound.ainvoke(state["messages"])]}

    async def tools(state: MessagesState) -> dict:
        answers = []
        for call in state["messages"][-1].tool_calls:
            arguments = dict(call["args"])
            justification = arguments.pop("justification", "")
            evidence = arguments.pop("evidence", "")
            answer = await send_call(
                connection,
                call["name"],
                arguments,
                agent_key=agent_key,
                requester=requester,
                session_reference=session_reference,
                origin_reference=f"{session_reference}-{call['id']}",
                requester_message=request,
                justification=justification,
                evidence=evidence,
                poll_interval=poll_interval,
                wait_limit=wait_limit,
            )
            if on_answer is not None:
                on_answer(call["name"], answer)
            answers.append(
                ToolMessage(answer.text, name=call["name"], tool_call_id=call["id"])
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
    request: str = "Read the notes of the team meeting and create the task they ask for.",
    model: BaseChatModel | None = None,
    poll_interval: float = 2.0,
    wait_limit: float = 600.0,
    recursion_limit: int = 200,
    on_answer: Callable[[str, GateAnswer], None] | None = None,
) -> list[BaseMessage]:
    """Run the agent once and return the messages of the conversation.

    Args:
        gate: The URL of the gate, or a FastMCP server in the same process.
        agent_key: The key of the agent, sent as its bearer token and in each ``_meta``.
        requester: The person for whom the agent acts.
        run_id: Names the session; each call of the run gets its own origin reference.
        request: The message of the person; sent as the ``requester_message`` of
            each call of the run.
        model: The chat model; the scripted model by default.
        poll_interval: Seconds between two come-backs to a call that waits, above
            0 and at most 60.
        wait_limit: The most seconds to wait for one call, above 0 and at most
            one day. The wait also ends at the deadline of the handle.
        recursion_limit: The most steps of the graph. A wait is one step.
        on_answer: Called with the tool and the ``GateAnswer`` of each call, when
            it is final. An exception that it raises ends the run.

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
            request=request,
            run_id=run_id,
            poll_interval=poll_interval,
            wait_limit=wait_limit,
            schemas=[model_schema(tool) for tool in tools if tool.name != ANSWER_TOOL],
            on_answer=on_answer,
        )
        state = await graph.ainvoke(
            {"messages": [HumanMessage(request)]},
            {"recursion_limit": recursion_limit},
        )
    finally:
        await connection.close()
    return state["messages"]
