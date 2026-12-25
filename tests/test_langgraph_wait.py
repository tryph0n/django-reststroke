import asyncio
import json

import pytest
from waiting_gate import waiting_gate

pytest.importorskip("langgraph", reason="run with `uv run --locked --group example`")

from langchain_core.messages import AIMessage, ToolMessage
from langgraph_agent.agent import run_agent
from langgraph_agent.scripted_model import ScriptedModel, scripted_call
from pydantic import Field

TOOL = "docs_search"


class OneCallModel(ScriptedModel):
    """Asks for one tool, then stops; counts its turns."""

    turns: list = Field(default_factory=list)

    def script(self, messages, offered) -> AIMessage:
        self.turns.append(len(messages))
        if any(isinstance(m, ToolMessage) for m in messages):
            return AIMessage("done")
        return scripted_call(messages, offered, TOOL, {"query": "leave"})


def test_a_wait_is_no_model_turn_and_its_end_reaches_the_model(tmp_path):
    model = OneCallModel()

    with waiting_gate(tmp_path) as (_stub, start_gate), start_gate() as url:
        messages = asyncio.run(
            run_agent(
                url,
                agent_key="key",
                requester="requester",
                run_id="run1",
                model=model,
                poll_interval=0.1,
                wait_limit=0.8,
                recursion_limit=5,
            )
        )

    answer = json.loads(next(m.content for m in messages if isinstance(m, ToolMessage)))
    assert (answer["answer"], answer["stopped"]) == ("pending", "wait_limit")
    assert len(model.turns) == 2
