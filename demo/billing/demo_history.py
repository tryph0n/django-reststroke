"""The history of calls that a first load of the demo writes.

The calls come through the services of reststroke, as the gate and the people
make them: the arrival (``receive_call()``) and the decision (``decide()``). The
load never calls the forward or the outcome: the gate asks the forward just
before it runs a tool, so each accepted call of the history stays "accepted".
"""

from typing import Any

from django.contrib.auth import get_user_model
from django.test.utils import override_settings

from billing.demo_data import (
    AGENT,
    AGENT_KEY,
    SECOND_AGENT,
    SECOND_AGENT_KEY,
    SECOND_AGENT_MISSING_TOOL,
)
from reststroke.calls.arrivals import receive_call
from reststroke.calls.decisions import decide
from reststroke.models import Call, Decision, Rule, RuleText, WaitingRuleText
from reststroke.rules.activations import activate_rule

# The session of the history. A load that finds a call in it adds nothing.
HISTORY_SESSION = "demo-history"

# The rule that the history renews after its calls: bob@entreprise.example
# writes the same text again and dave@entreprise.example activates it, so the
# rule gets a second version and an
# activation. The calls above cite its first version.
RENEWED_RULE_TOOL = "read_invoice_note"

# Requester, tool, arguments, the decision of a person on the call (the person,
# the outcome and the reason) or None. The rules answer the others: a read of a
# note is accepted, a list of names that asks for "contacts" is refused, a
# credit note of at most 20.00 is accepted, a credit note above 20.00 or a call
# to send_message waits. The first lines are the
# oldest.
HISTORY: tuple[tuple[str, str, dict[str, Any], tuple[str, str, str] | None], ...] = (
    ("alice@entreprise.example", "read_invoice_note", {"invoice": "F-2026-002"}, None),
    ("alice@entreprise.example", "list_customer_names", {"include": "contacts"}, None),
    ("carol@entreprise.example", "read_invoice_note", {"invoice": "F-2026-005"}, None),
    (
        "carol@entreprise.example",
        "issue_credit_note",
        {
            "invoice": "F-2026-005",
            "amount": "50.00",
            "reason": "Geste commercial demandé par le client.",
        },
        (
            "dave@entreprise.example",
            Decision.Outcome.REFUSED,
            "Aucune raison de livraison ou de qualité.",
        ),
    ),
    (
        "alice@entreprise.example",
        "issue_credit_note",
        {
            "invoice": "F-2026-003",
            "amount": "80.00",
            "reason": "Article livré endommagé.",
        },
        (
            "dave@entreprise.example",
            Decision.Outcome.ACCEPTED,
            "Photo de l’article reçue.",
        ),
    ),
    (
        "carol@entreprise.example",
        "send_message",
        {
            "to": "fournisseur@example.net",
            "subject": "Retard de livraison",
            "body": "Bonjour, pouvez-vous confirmer la date de livraison ?",
        },
        None,
    ),
    (
        "alice@entreprise.example",
        "issue_credit_note",
        {
            "invoice": "F-2026-001",
            "amount": "30.00",
            "reason": "Retard de livraison de trois jours.",
        },
        None,
    ),
    (
        "carol@entreprise.example",
        "issue_credit_note",
        {
            "invoice": "F-2026-005",
            "amount": "15.00",
            "reason": "Emballage abîmé.",
        },
        None,
    ),
)


def write_history() -> int:
    """Write the history of calls, unless the session of each agent has a call.

    The call of the second agent has its own guard, so a database that holds
    the history of the first agent still gets it.

    Returns:
        The number of calls written, 0 when the history exists.
    """
    # The decisions of the history have no request, and with a check of the
    # sign-in ways set, a decision with no request is refused. The rule is off
    # for this call only: override_settings puts the setting back when the
    # call ends, also on an error.
    with override_settings(RESTSTROKE_PERSON_SIGN_IN_CHECK=None):
        return _write_first_agent_history() + _write_second_agent_call()


def _write_first_agent_history() -> int:
    if _has_call(AGENT):
        return 0
    people = {user.email: user for user in get_user_model().objects.all()}
    for number, (requester, tool, arguments, decision) in enumerate(HISTORY, 1):
        call = receive_call(
            agent_key=AGENT_KEY,
            requester=requester,
            server="billing",
            tool=tool,
            session_reference=HISTORY_SESSION,
            origin_reference=f"{HISTORY_SESSION}-{number}",
            arguments=arguments,
            requester_message="Demande reçue par le support.",
            justification="La demande du client le prévoit.",
        )
        if decision is not None:
            person, outcome, reason = decision
            decide(
                call,
                people[person],
                outcome,
                reason,
                fingerprint=call.compute_fingerprint(),
            )
    _renew_rule(people["bob@entreprise.example"], people["dave@entreprise.example"])
    return len(HISTORY)


def _write_second_agent_call() -> int:
    """Write the call of the second agent to the tool that its list lacks.

    The requester has every right on the tool and may see the invoice, so the
    "accept" rule of the tool would accept the call, but the agent has no right
    to the tool: the call waits for a person (``agent_without_right``).
    """
    if _has_call(SECOND_AGENT):
        return 0
    receive_call(
        agent_key=SECOND_AGENT_KEY,
        requester="alice@entreprise.example",
        server="billing",
        tool=SECOND_AGENT_MISSING_TOOL,
        session_reference=HISTORY_SESSION,
        origin_reference=f"{HISTORY_SESSION}-second-agent",
        arguments={"invoice": "F-2026-001"},
        requester_message="Relance du client : lire la note de la facture.",
        justification="La relance cite la note de la facture.",
    )
    return 1


def _has_call(agent: str) -> bool:
    return Call.objects.filter(
        session__agent__name=agent, session__reference=HISTORY_SESSION
    ).exists()


def _renew_rule(author: Any, activator: Any) -> None:
    rule = Rule.objects.get(
        tool__name=RENEWED_RULE_TOOL, in_force__effect=Rule.Effect.ACCEPT
    )
    text = {name: getattr(rule.in_force, name) for name in RuleText.text_field_names()}
    waiting = WaitingRuleText.objects.create(rule=rule, author=author, **text)
    activate_rule(rule, activator, waiting.text_fingerprint())
