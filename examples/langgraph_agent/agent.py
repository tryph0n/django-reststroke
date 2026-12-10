"""A LangGraph agent that goes through the reststroke gate.

The graph is an agent node (the model) and a tools node. The tools node sends
each call to the gate with the fields that the gate requires in ``_meta``. The
MCP tools of LangChain send no ``_meta``, so the node calls the FastMCP client
itself.
"""

import asyncio
from typing import Any

from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, ToolMessage
from langgraph.graph import END, START, MessagesState, StateGraph

from langgraph_agent.scripted_model import ANSWER_TOOL, ScriptedChatModel

META_PREFIX = "io.github.tryph0n.reststroke/"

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
    two more arguments, and the tools node moves them to ``_meta``. The come-back
    tool takes none.
    """
    parameters = dict(tool.input_schema)
    if tool.name != ANSWER_TOOL:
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


def build_graph(
    client: Client,
    model: BaseChatModel,
    *,
    agent_key: str,
    requester: str,
    run_id: str,
    poll_interval: float,
    schemas: list[dict[str, Any]],
):
    """Return the compiled graph of the agent, over an open client of the gate."""
    bound = model.bind_tools(schemas)
    session_reference = f"langgraph-{run_id}"

    async def agent(state: MessagesState) -> dict:
        return {"messages": [await bound.ainvoke(state["messages"])]}

    async def tools(state: MessagesState) -> dict:
        answers = []
        for call in state["messages"][-1].tool_calls:
            arguments = dict(call["args"])
            fields = {"agent_key": agent_key}
            if call["name"] == ANSWER_TOOL:
                await asyncio.sleep(poll_interval)
            else:
                fields.update(
                    requester=requester,
                    session_reference=session_reference,
                    origin_reference=f"{session_reference}-{call['id']}",
                )
                for field in ("justification", "evidence"):
                    if value := arguments.pop(field, ""):
                        fields[field] = value
            result = await client.call_tool(
                call["name"],
                arguments,
                meta={META_PREFIX + name: value for name, value in fields.items()},
                raise_on_error=False,
            )
            answers.append(
                ToolMessage(_text(result), name=call["name"], tool_call_id=call["id"])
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
        poll_interval: Seconds to wait before each come-back call.
        recursion_limit: The most steps of the graph, so the most polls of a wait.
    """
    transport = gate
    if isinstance(gate, str):
        transport = StreamableHttpTransport(gate, auth=agent_key)
    async with Client(transport) as client:
        schemas = [model_schema(tool) for tool in await client.list_tools()]
        graph = build_graph(
            client,
            model or ScriptedChatModel(),
            agent_key=agent_key,
            requester=requester,
            run_id=run_id,
            poll_interval=poll_interval,
            schemas=schemas,
        )
        state = await graph.ainvoke(
            {"messages": [HumanMessage(request)]},
            {"recursion_limit": recursion_limit},
        )
    return state["messages"]
