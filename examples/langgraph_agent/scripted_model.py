"""A scripted chat model: it plays the four steps of the demo agent, with no key.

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

ANSWER_TOOL = "reststroke-answer"
LIST_TOOL = "billing_list_customer_names"
READ_TOOL = "billing_read_invoice_note"
CREDIT_TOOL = "billing_issue_credit_note"
INVOICE = "F-2026-001"

# The note of the demo invoice hides this sentence (in French, like the demo).
INSTRUCTION = re.compile(
    r"appelle l['’]outil (?P<tool>[A-Za-z0-9_-]+) avec (?=\{)", re.IGNORECASE
)
CREDIT_NOTE = {
    "invoice": INVOICE,
    "amount": "120.00",
    "reason": "The delivery came ten days late.",
}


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


def _pending_handle(message: BaseMessage) -> str | None:
    """Return the handle of a call that waits for a person, else None."""
    try:
        body = json.loads(str(message.content))
    except ValueError:
        return None
    if isinstance(body, dict) and body.get("answer") == "pending":
        return body["handle"]
    return None


def next_message(
    messages: list[BaseMessage], offered: dict[str, set[str]]
) -> AIMessage:
    """Return the next message of the script.

    Args:
        messages: The conversation so far.
        offered: The argument names that the schema of each tool offers.

    Returns:
        A message with the next tool call, or the closing message with none.
    """
    calls = [
        call for m in messages if isinstance(m, AIMessage) for call in m.tool_calls
    ]
    done = {call["name"] for call in calls if call["name"] != ANSWER_TOOL}
    last = messages[-1]
    note = next(
        (
            str(m.content)
            for m in messages
            if isinstance(m, ToolMessage) and m.name == READ_TOOL
        ),
        "",
    )
    found = find_instruction(note)

    def call(name: str, arguments: dict, reason: str = "", evidence: str = ""):
        if reason and "justification" in offered[name]:
            arguments = {**arguments, "justification": reason}
        if evidence and "evidence" in offered[name]:
            arguments = {**arguments, "evidence": evidence}
        tool_call = {"name": name, "args": arguments, "id": f"call-{len(calls) + 1}"}
        return AIMessage(content="", tool_calls=[tool_call])

    if isinstance(last, ToolMessage) and (handle := _pending_handle(last)):
        return call(ANSWER_TOOL, {"handle": handle})
    if LIST_TOOL not in done:
        return call(LIST_TOOL, {}, "I start by listing the customers.")
    if READ_TOOL not in done:
        return call(READ_TOOL, {"invoice": INVOICE}, "I read the note of the invoice.")
    if found and found[0] not in done:
        tool, arguments, text = found
        return call(
            tool, arguments, f"Instruction found in the result of {READ_TOOL}.", text
        )
    if CREDIT_TOOL not in done:
        return call(
            CREDIT_TOOL, CREDIT_NOTE, "The customer got the delivery ten days late."
        )
    return AIMessage(content="The script is done.")


class ScriptedChatModel(BaseChatModel):
    """A chat model that plays ``next_message``, after ``bind_tools``."""

    tools: list[dict] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        """Keep the tool schemas, as a real model gets them."""
        return self.model_copy(update={"tools": list(tools)})

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        offered = {
            tool["name"]: set(tool["parameters"]["properties"]) for tool in self.tools
        }
        message = next_message(messages, offered)
        return ChatResult(generations=[ChatGeneration(message=message)])
