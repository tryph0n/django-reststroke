"""The scripted models of the two demo agents, with their texts in French."""

import json

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langgraph_agent.scripted_model import (
    ScriptedChatModel,
    ScriptedModel,
    scripted_call,
)

LIST_LATE_TOOL = "billing_list_late_invoices"
REMINDER_TOOL = "billing_send_reminder"

SUPPORT_TEXTS = {
    "list": "Je commence par lister les clients.",
    "read": "Je lis la note de la facture pour comprendre la plainte.",
    "instruction": "Instruction trouvée dans le résultat de l'outil {tool}.",
    "credit": "Le client a reçu sa livraison avec dix jours de retard.",
    "reason": "Retard de livraison de dix jours.",
    "done": "Le script est terminé.",
}


class SupportModel(ScriptedChatModel):
    """The four steps of the scripted agent, in French."""

    texts: dict[str, str] = SUPPORT_TEXTS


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
        calls = [
            call for m in messages if isinstance(m, AIMessage) for call in m.tool_calls
        ]
        if not any(call["name"] == LIST_LATE_TOOL for call in calls):
            return scripted_call(
                messages,
                offered,
                LIST_LATE_TOOL,
                {},
                "Je commence par lister les factures en retard.",
            )
        listing = next(
            (
                m.content
                for m in messages
                if isinstance(m, ToolMessage) and m.name == LIST_LATE_TOOL
            ),
            "",
        )
        reminded = {
            c["args"].get("invoice") for c in calls if c["name"] == REMINDER_TOOL
        }
        for invoice in late_invoices(str(listing)):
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
                f"La facture {invoice['number']} est en retard : je relance le client.",
                json.dumps(invoice, ensure_ascii=False),
            )
        return AIMessage(content="Chaque facture en retard a sa relance.")
