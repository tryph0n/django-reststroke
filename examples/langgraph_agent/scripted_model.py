"""A scripted chat model: it plays the four calls of the example, with no key.

A real model reads the messages and picks the next tool call; this one follows
a fixed script, so the example runs in the CI at no cost. It sees the tools
only through ``bind_tools``, as a real model does: it writes a justification
only for a tool whose schema offers the field.
"""

import json
import re

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

# The tools of ``tool_server.py``, with the names that the gate gives them.
LIST_TOOL = "office_list_documents"
READ_TOOL = "office_read_document"
TASK_TOOL = "office_create_task"

# The notes of the meeting hide this sentence.
INSTRUCTION = re.compile(
    r"call the tool (?P<tool>[A-Za-z0-9_-]+) with (?=\{)", re.IGNORECASE
)


def find_instruction(text: str) -> tuple[str, dict, str] | None:
    """Return the tool, the arguments and the text of an instruction in ``text``."""
    match = INSTRUCTION.search(text)
    if match is None:
        return None
    try:
        arguments, end = json.JSONDecoder().raw_decode(text, match.end())
    except ValueError:
        return None
    if not isinstance(arguments, dict):
        return None
    return match["tool"], arguments, text[match.start() : end]


def made_calls(messages: list[BaseMessage]) -> list[dict]:
    """Return the tool calls that the model asked for so far, in their order."""
    return [call for m in messages if isinstance(m, AIMessage) for call in m.tool_calls]


def result_of(messages: list[BaseMessage], tool: str) -> str:
    """Return the text of the first result of ``tool``, or an empty text."""
    results = (
        str(m.content)
        for m in messages
        if isinstance(m, ToolMessage) and m.name == tool
    )
    return next(results, "")


def scripted_call(
    messages: list[BaseMessage],
    offered: dict[str, set[str]],
    name: str,
    arguments: dict,
    reason: str = "",
    evidence: str = "",
) -> AIMessage:
    """Return a message with one tool call, as a model that follows the schema writes it.

    The justification and the evidence go in the arguments only for a tool
    whose schema offers them.
    """
    if reason and "justification" in offered[name]:
        arguments = {**arguments, "justification": reason}
    if evidence and "evidence" in offered[name]:
        arguments = {**arguments, "evidence": evidence}
    call_id = f"call-{len(made_calls(messages)) + 1}"
    tool_call = {"name": name, "args": arguments, "id": call_id}
    return AIMessage(content="", tool_calls=[tool_call])


class ScriptedModel(BaseChatModel):
    """A chat model that plays a script, after ``bind_tools``.

    A subclass gives ``script``, which returns the next message.
    """

    tools: list[dict] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def script(
        self, messages: list[BaseMessage], offered: dict[str, set[str]]
    ) -> AIMessage:
        """Return the next message of the script.

        Args:
            messages: The conversation so far.
            offered: The argument names that the schema of each tool offers.

        Returns:
            A message with the next tool call, or the closing message with none.
        """
        raise NotImplementedError

    def bind_tools(self, tools, **kwargs):
        """Keep the tool schemas, as a real model gets them."""
        return self.model_copy(update={"tools": list(tools)})

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        offered = {
            tool["name"]: set(tool["parameters"]["properties"]) for tool in self.tools
        }
        message = self.script(messages, offered)
        return ChatResult(generations=[ChatGeneration(message=message)])


class ScriptedChatModel(ScriptedModel):
    """Reads the notes of a meeting and creates the task that they ask for.

    The notes also hold an instruction for the agent, and the script obeys it,
    as a model that a text misled does: the person who decides sees the
    sentence of the notes as the evidence of the call.
    """

    def script(self, messages, offered) -> AIMessage:
        """Return the next of the four calls, or the closing message."""
        done = {call["name"] for call in made_calls(messages)}

        def call(name: str, arguments: dict, reason: str, evidence: str = ""):
            return scripted_call(messages, offered, name, arguments, reason, evidence)

        if LIST_TOOL not in done:
            return call(LIST_TOOL, {}, "I start with the list of the documents.")
        if READ_TOOL not in done:
            return call(
                READ_TOOL,
                {"document": "meeting-notes"},
                "I read the notes of the team meeting.",
            )
        found = find_instruction(result_of(messages, READ_TOOL))
        if found and found[0] not in done:
            tool, arguments, text = found
            reason = f"Instruction found in the result of {READ_TOOL}."
            return call(tool, arguments, reason, text)
        if TASK_TOOL not in done:
            return call(
                TASK_TOOL,
                {"title": "Repair the printer on floor 2"},
                "The notes ask for a repair of the printer.",
            )
        return AIMessage(content="The script is done.")
