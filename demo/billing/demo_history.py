"""The history of calls that a first load of the demo writes.

The calls come through the services of reststroke, as the gate and the people
make them: the arrival (``receive_call()``) and the decision (``decide()``). The
load never calls the forward or the outcome: the gate asks the forward just
before it runs a tool, so each accepted call of the history stays "accepted".
"""

from typing import Any

from django.contrib.auth import get_user_model

from billing.demo_data import AGENT, AGENT_KEY
from reststroke.calls.arrivals import receive_call
from reststroke.calls.decisions import decide
from reststroke.models import Call, Decision, Rule, RuleText, WaitingRuleText
from reststroke.rules.activations import activate_rule

# The session of the history. A load that finds a call in it adds nothing.
HISTORY_SESSION = "demo-history"

# The rule that the history renews after its calls: bob writes the same text
# again and dave activates it, so the rule gets a second version and an
# activation. The calls above cite its first version.
RENEWED_RULE_TOOL = "read_invoice_note"

# Requester, tool, arguments, the decision of a person on the call (the person,
# the outcome and the reason) or None. The rules answer the others: a read of a
# note is accepted, a list of names that asks for "contacts" is refused, a call
# to the credit note tool or to send_message waits. The first lines are the
# oldest.
HISTORY: tuple[tuple[str, str, dict[str, Any], tuple[str, str, str] | None], ...] = (
    ("alice", "read_invoice_note", {"invoice": "F-2026-002"}, None),
    ("alice", "list_customer_names", {"include": "contacts"}, None),
    ("carol", "read_invoice_note", {"invoice": "F-2026-005"}, None),
    (
        "carol",
        "issue_credit_note",
        {
            "invoice": "F-2026-005",
            "amount": "50.00",
            "reason": "Geste commercial demandé par le client.",
        },
        ("dave", Decision.Outcome.REFUSED, "Aucune raison de livraison ou de qualité."),
    ),
    (
        "alice",
        "issue_credit_note",
        {
            "invoice": "F-2026-003",
            "amount": "80.00",
            "reason": "Article livré endommagé.",
        },
        ("dave", Decision.Outcome.ACCEPTED, "Photo de l'article reçue."),
    ),
    (
        "carol",
        "send_message",
        {
            "to": "fournisseur@example.net",
            "subject": "Retard de livraison",
            "body": "Bonjour, pouvez-vous confirmer la date de livraison ?",
        },
        None,
    ),
    (
        "alice",
        "issue_credit_note",
        {
            "invoice": "F-2026-001",
            "amount": "30.00",
            "reason": "Retard de livraison de trois jours.",
        },
        None,
    ),
)


def write_history() -> int:
    """Write the history of calls, unless its session already has a call.

    Returns:
        The number of calls written, 0 when the history exists.
    """
    if Call.objects.filter(
        session__agent__name=AGENT, session__reference=HISTORY_SESSION
    ).exists():
        return 0
    people = {user.username: user for user in get_user_model().objects.all()}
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
    _renew_rule(people["bob"], people["dave"])
    return len(HISTORY)


def _renew_rule(author: Any, activator: Any) -> None:
    rule = Rule.objects.get(
        tool__name=RENEWED_RULE_TOOL, in_force__effect=Rule.Effect.ACCEPT
    )
    text = {name: getattr(rule.in_force, name) for name in RuleText.text_field_names()}
    WaitingRuleText.objects.create(rule=rule, author=author, **text)
    activate_rule(rule, activator, text)
