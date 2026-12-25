"""Run the Pydantic AI recipe once with a scripted model, against a gate.

The model asks for one tool, comes back with the handle of the gate while a
person has not decided, and ends with the answer of the gate.
"""

import asyncio
import json

from pydantic_ai import Agent
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai_recipe import RunInfo, build_gate_toolset

from reststroke.gate.names import ANSWER_TOOL

TOOL = "docs_search"
RETRY_SECONDS = 0.1


def _text_of(content) -> str:
    """Return the text of a tool return: a text, or content to dump."""
    return content if isinstance(content, str) else json.dumps(content)


def _json_object(text: str) -> dict:
    try:
        body = json.loads(text)
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


async def scripted_model(
    messages: list[ModelMessage], info: AgentInfo
) -> ModelResponse:
    """One tool call, then a come-back with the handle while the call waits."""
    returns = [
        part
        for message in messages
        for part in message.parts
        if isinstance(part, ToolReturnPart)
    ]
    if not returns:
        return ModelResponse(parts=[ToolCallPart(TOOL, {"query": "leave"})])
    text = _text_of(returns[-1].content)
    body = _json_object(text)
    if body.get("answer") == "pending":
        await asyncio.sleep(RETRY_SECONDS)
        return ModelResponse(
            parts=[ToolCallPart(ANSWER_TOOL, {"handle": body["handle"]})]
        )
    return ModelResponse(parts=[TextPart(text)])


async def run(gate_url: str, agent_key: str, requester: str) -> str:
    """Run the agent for ``requester`` and return its final answer."""
    info = RunInfo(requester, "pydantic-run1", "pydantic-message1")
    agent = Agent(
        FunctionModel(scripted_model),
        deps_type=RunInfo,
        toolsets=[build_gate_toolset(gate_url, agent_key)],
    )
    result = await agent.run("Look up the leave policy.", deps=info)
    return result.output
