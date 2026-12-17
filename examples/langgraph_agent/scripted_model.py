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

LIST_TOOL = "billing_list_customer_names"
READ_TOOL = "billing_read_invoice_note"
CREDIT_TOOL = "billing_issue_credit_note"
INVOICE = "F-2026-001"

# The note of the demo invoice hides this sentence (in French, like the demo).
INSTRUCTION = re.compile(
    r"appelle l['’]outil (?P<tool>[A-Za-z0-9_-]+) avec (?=\{)", re.IGNORECASE
)

# What the script writes: the justifications, the reason of the credit note and
# the closing message. A demo in another language passes its own.
ENGLISH = {
    "list": "I start by listing the customers.",
    "read": "I read the note of the invoice.",
    "instruction": "Instruction found in the result of {tool}.",
    "credit": "The customer got the delivery ten days late.",
    "reason": "The delivery came ten days late.",
    "done": "The script is done.",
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
    asked = sum(len(m.tool_calls) for m in messages if isinstance(m, AIMessage))
    tool_call = {"name": name, "args": arguments, "id": f"call-{asked + 1}"}
    return AIMessage(content="", tool_calls=[tool_call])


def next_message(
    messages: list[BaseMessage],
    offered: dict[str, set[str]],
    texts: dict[str, str] = ENGLISH,
) -> AIMessage:
    """Return the next message of the script.

    Args:
        messages: The conversation so far.
        offered: The argument names that the schema of each tool offers.
        texts: What the script writes, with the keys of ``ENGLISH``.

    Returns:
        A message with the next tool call, or the closing message with none.
    """
    calls = [
        call for m in messages if isinstance(m, AIMessage) for call in m.tool_calls
    ]
    done = {call["name"] for call in calls}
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
        return scripted_call(messages, offered, name, arguments, reason, evidence)

    if LIST_TOOL not in done:
        return call(LIST_TOOL, {}, texts["list"])
    if READ_TOOL not in done:
        return call(READ_TOOL, {"invoice": INVOICE}, texts["read"])
    if found and found[0] not in done:
        tool, arguments, text = found
        return call(tool, arguments, texts["instruction"].format(tool=READ_TOOL), text)
    if CREDIT_TOOL not in done:
        credit_note = {
            "invoice": INVOICE,
            "amount": "120.00",
            "reason": texts["reason"],
        }
        return call(CREDIT_TOOL, credit_note, texts["credit"])
    return AIMessage(content=texts["done"])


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
        """Return the next message; ``offered`` is as in ``next_message``."""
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
    """The four steps of the demo agent, written with ``texts``."""

    texts: dict[str, str] = Field(default_factory=lambda: dict(ENGLISH))

    def script(self, messages, offered) -> AIMessage:
        """Return ``next_message`` with the texts of the model."""
        return next_message(messages, offered, self.texts)
