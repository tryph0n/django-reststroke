"""Run the OpenAI Agents SDK recipe once with a scripted model, against a gate.

The model asks for one tool, comes back with the handle of the gate while a
person has not decided, and ends with the answer of the gate. The final answer
goes to the standard output.
"""

import argparse
import asyncio
import json
import time
from pathlib import Path

from agents import (
    Agent,
    Model,
    ModelResponse,
    Runner,
    Usage,
    set_tracing_disabled,
)
from openai.types.responses import (
    ResponseFunctionToolCall,
    ResponseOutputMessage,
    ResponseOutputText,
)
from openai_agents_recipe import RunInfo, build_gate_server

from reststroke.gate.names import ANSWER_TOOL

TOOL = "docs_search"
RETRY_SECONDS = 0.1


class ScriptedModel(Model):
    """One tool call, then a come-back with the handle while the call waits."""

    async def get_response(self, system_instructions, input, *args, **kwargs):
        outputs = [item for item in input if item.get("type") == "function_call_output"]
        if not outputs:
            return self._call(TOOL, {"query": "leave"})
        text = _text_of(outputs[-1]["output"])
        body = _json_object(text)
        if body.get("answer") == "pending":
            await asyncio.sleep(RETRY_SECONDS)
            return self._call(ANSWER_TOOL, {"handle": body["handle"]})
        return self._response(
            ResponseOutputMessage(
                id="message",
                role="assistant",
                status="completed",
                type="message",
                content=[
                    ResponseOutputText(text=text, type="output_text", annotations=[])
                ],
            )
        )

    def stream_response(self, *args, **kwargs):
        raise NotImplementedError

    def _call(self, name, arguments):
        return self._response(
            ResponseFunctionToolCall(
                call_id=f"call-{time.monotonic_ns()}",
                name=name,
                arguments=json.dumps(arguments),
                type="function_call",
            )
        )

    def _response(self, item):
        return ModelResponse(output=[item], usage=Usage(), response_id=None)


def _text_of(output):
    """Return the text of a tool output: a text, or a list of text parts."""
    if isinstance(output, str):
        return output
    return "".join(part.get("text", "") for part in output)


def _json_object(text):
    try:
        body = json.loads(text)
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


async def run(gate_url, agent_key, requester) -> str:
    """Run the agent for ``requester`` and return its final answer."""
    info = RunInfo(requester, "openai-run1", "openai-message1")
    async with build_gate_server(gate_url, agent_key) as server:
        agent = Agent(name="assistant", model=ScriptedModel(), mcp_servers=[server])
        result = await Runner.run(
            agent, "Look up the leave policy.", context=info, max_turns=300
        )
    return result.final_output


def main() -> None:
    """Run the recipe against a gate and print the final answer."""
    parser = argparse.ArgumentParser(prog="python openai_agents_run.py")
    parser.add_argument("--gate-url", required=True)
    parser.add_argument("--agent-key-file", type=Path, required=True)
    parser.add_argument("--requester", required=True)
    options = parser.parse_args()
    # The SDK exports each run to its provider when OPENAI_API_KEY is set.
    set_tracing_disabled(True)
    key = options.agent_key_file.read_text().strip()
    print(asyncio.run(run(options.gate_url, key, options.requester)))


if __name__ == "__main__":
    main()
