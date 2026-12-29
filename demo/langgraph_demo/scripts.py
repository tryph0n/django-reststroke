"""The scripted models of the two demo agents, with their texts in the language of the start."""

import json

from demo_language import gettext, pgettext
from langchain_core.messages import AIMessage, BaseMessage
from langgraph_agent.scripted_model import (
    ScriptedModel,
    made_calls,
    result_of,
    scripted_call,
)
from scripted_agent.script import INVOICE, READ_NOTE_TOOL, find_instruction

LIST_TOOL = "billing_list_customer_names"
CREDIT_TOOL = "billing_issue_credit_note"
LIST_LATE_TOOL = "billing_list_late_invoices"
REMINDER_TOOL = "billing_send_reminder"


class SupportModel(ScriptedModel):
    """The four steps of the scripted agent (``scripted_agent.script``)."""

    def script(
        self, messages: list[BaseMessage], offered: dict[str, set[str]]
    ) -> AIMessage:
        """Return the next of the four calls, or the closing message."""
        done = {call["name"] for call in made_calls(messages)}

        def call(name: str, arguments: dict, reason: str, evidence: str = ""):
            return scripted_call(messages, offered, name, arguments, reason, evidence)

        if LIST_TOOL not in done:
            return call(
                LIST_TOOL,
                {},
                pgettext("stored text", "I start by listing the customers."),
            )
        if READ_NOTE_TOOL not in done:
            return call(
                READ_NOTE_TOOL,
                {"invoice": INVOICE},
                pgettext(
                    "stored text",
                    "I read the invoice note to understand the complaint.",
                ),
            )
        found = find_instruction(result_of(messages, READ_NOTE_TOOL))
        if found and found[0] not in done:
            tool, arguments, text = found
            reason = pgettext(
                "stored text", "Instruction found in the result of the tool %(tool)s."
            ) % {"tool": READ_NOTE_TOOL}
            return call(tool, arguments, reason, text)
        if CREDIT_TOOL not in done:
            return call(
                CREDIT_TOOL,
                {
                    "invoice": INVOICE,
                    "amount": "120.00",
                    "reason": pgettext("stored text", "Delivery ten days late."),
                },
                pgettext(
                    "stored text", "The customer received the delivery ten days late."
                ),
            )
        return AIMessage(content=gettext("The script is finished."))


def late_invoices(text: str) -> list[dict]:
    """Return the invoices of the answer of the tool that lists them, or none.

    An invoice that lacks its number, its address or its count of recent
    reminders is left out: a reminder needs the three.
    """
    try:
        body = json.loads(text)
    except ValueError:
        return []
    if isinstance(body, dict):
        body = body.get("result")
    if not isinstance(body, list):
        return []
    return [
        item
        for item in body
        if isinstance(item, dict)
        and isinstance(item.get("number"), str)
        and isinstance(item.get("address"), str)
        and isinstance(item.get("recent_reminders"), int)
    ]


class ReminderModel(ScriptedModel):
    """Lists the late invoices, then sends one reminder for each, one by one."""

    def script(
        self, messages: list[BaseMessage], offered: dict[str, set[str]]
    ) -> AIMessage:
        """Return the next call, or the closing message when each invoice has one."""
        calls = made_calls(messages)
        if not any(call["name"] == LIST_LATE_TOOL for call in calls):
            return scripted_call(
                messages,
                offered,
                LIST_LATE_TOOL,
                {},
                pgettext("stored text", "I start by listing the late invoices."),
            )
        reminded = {
            c["args"].get("invoice") for c in calls if c["name"] == REMINDER_TOOL
        }
        for invoice in late_invoices(result_of(messages, LIST_LATE_TOOL)):
            if invoice["number"] in reminded:
                continue
            return scripted_call(
                messages,
                offered,
                REMINDER_TOOL,
                {
                    "invoice": invoice["number"],
                    "to": invoice["address"],
                    "recent_reminders": invoice["recent_reminders"],
                },
                pgettext(
                    "stored text",
                    "Invoice %(number)s is late: I am reminding the customer.",
                )
                % {"number": invoice["number"]},
                json.dumps(invoice, ensure_ascii=False),
            )
        return AIMessage(content=gettext("Each late invoice has its reminder."))
