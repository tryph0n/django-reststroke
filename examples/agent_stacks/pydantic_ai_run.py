"""Run the Pydantic AI recipe once with a scripted model, against a gate.

The model asks for one tool and ends with the answer that the tool gives. The
hook of the recipe waits for the person, so the model makes two requests in all.
``run`` returns the result of the run, with its output and its usage.
"""

from pydantic_ai import Agent, AgentRunResult
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai_recipe import RunInfo, build_gate_toolset

TOOL = "docs_search"


def scripted_model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    """One tool call, then the content of its result as the final answer."""
    returns = [
        part
        for message in messages
        for part in message.parts
        if isinstance(part, ToolReturnPart)
    ]
    if not returns:
        return ModelResponse(parts=[ToolCallPart(TOOL, {"query": "leave"})])
    return ModelResponse(parts=[TextPart(str(returns[-1].content))])


async def run(gate_url: str, agent_key: str, requester: str) -> AgentRunResult:
    """Run the agent for ``requester`` and return the result of the run."""
    info = RunInfo(requester, "pydantic-run1", "pydantic-message1")
    agent = Agent(
        FunctionModel(scripted_model),
        deps_type=RunInfo,
        toolsets=[build_gate_toolset(gate_url, agent_key, poll_interval=0.1)],
    )
    return await agent.run("Look up the leave policy.", deps=info)
