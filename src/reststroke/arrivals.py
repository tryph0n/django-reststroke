"""The arrival of a tool call from a gate."""

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from reststroke.models import (
    Agent,
    AgentSession,
    AuditEntry,
    Call,
    Decision,
    Rule,
    Tool,
)
from reststroke.rights import agent_has_right, can_make_call, can_see_target
from reststroke.rules import REFUSED_BY_RULE, RuleOutcome, evaluate_rules
from reststroke.statuses import CallStatus
from reststroke.utils.days import start_of_day
from reststroke.utils.declaration import UNSTORABLE_CHARACTER, check_arguments
from reststroke.utils.text import has_unstorable, visible, visible_text

# The agent, requester, server, tool, session reference or origin reference holds
# U+0000 or a surrogate code point. No stored name has one, and a visible mark
# would change a reference, so the request is an error.
INVALID_CHARACTER = "invalid_character"
# No agent has this name.
UNKNOWN_AGENT = "unknown_agent"
# No user has this user name.
UNKNOWN_REQUESTER = "unknown_requester"
# No tool has this server and name.
UNKNOWN_TOOL = "unknown_tool"
# The requester is an inactive user: an inactive user has no rights.
INACTIVE_REQUESTER = "inactive_requester"
# The call names a record that the requester cannot see, that does not exist, or
# that the host did not say who can see. One code for the three, so that the
# refusal never shows that a record exists.
TARGET_NOT_VISIBLE = "target_not_visible"
# The requester has no right to make calls to the tool, so a person with the
# right to decide must accept the call, even when an "accept" rule matches.
ABOVE_RIGHTS = "above_rights"
# An "accept" rule passed a call from an agent that has no right to the tool.
AGENT_WITHOUT_RIGHT = "agent_without_right"


def _used_up_budgets(rules: list[Rule]) -> frozenset[int]:
    pks = [
        rule.pk
        for rule in rules
        if rule.effect == Rule.Effect.ACCEPT and rule.daily_budget is not None
    ]
    if not pks:
        return frozenset()
    budgets = {
        rule.pk: rule.daily_budget
        for rule in Rule.objects.select_for_update().filter(pk__in=pks).order_by("pk")
        if rule.daily_budget is not None
    }
    counts = {
        row["rule"]: row["n"]
        for row in Decision.objects.filter(
            outcome=Decision.Outcome.ACCEPTED,
            rule__in=[str(pk) for pk in budgets],
            decided_at__gte=start_of_day(timezone.now()),
        )
        .values("rule")
        .annotate(n=Count("pk"))
    }
    return frozenset(
        pk for pk, budget in budgets.items() if counts.get(str(pk), 0) >= budget
    )


class ArrivalError(Exception):
    """A request that cannot become a stored call, with the code of the reason."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def receive_call(
    *,
    agent: str,
    requester: str,
    server: str,
    tool: str,
    session_reference: str,
    origin_reference: str,
    arguments: dict[str, object] | None = None,
    requester_message: str = "",
    justification: str = "",
    evidence: str = "",
) -> Call:
    """Store a call with the answer of its rules and return it.

    The agent, the requester and the tool are looked up first, then the rules of
    the tool give the status (no rule waits for a person). A call that does not
    match the arguments that the tool declares, or whose requester is inactive,
    is refused first, with no rule and no decision: its audit entry holds the
    code of the reason (#177, #179). So is a call that names a record that the
    requester cannot see (code ``target_not_visible``, #181). Each other call is classed, within the
    rights of the requester or above them; an "accept" rule never passes a call
    above them, which waits for a person (#179). A call that an "accept" rule
    passes from an agent with no right to the tool keeps that status, and its
    audit entry holds the code ``agent_without_right``: a "refuse" rule still
    refuses it and no rule leaves it waiting (#180). The session, the
    call, the decision of an accept or refuse rule and the audit entry are in
    one transaction (#18). In that transaction, the "accept" rules that have a
    daily budget are locked first and their acceptances since midnight are
    counted, so two calls at the same moment cannot both pass the last call of a
    budget (#131). An ``ArrivalError`` stores nothing: it is also the answer to
    a name or a reference with U+0000 or a surrogate code point (#178). The
    same characters in an argument refuse the call, which is stored with a
    visible mark in place of each; in the message, the justification and the
    evidence they are replaced by a mark before the fingerprint and the save.
    """
    names = (agent, requester, server, tool, session_reference, origin_reference)
    if any(has_unstorable(name) for name in names):
        raise ArrivalError(INVALID_CHARACTER)
    user_model = get_user_model()
    try:
        found_agent = Agent.objects.get(name=agent)
    except Agent.DoesNotExist:
        raise ArrivalError(UNKNOWN_AGENT) from None
    try:
        found_requester = user_model._default_manager.get_by_natural_key(requester)
    except user_model.DoesNotExist:
        raise ArrivalError(UNKNOWN_REQUESTER) from None
    try:
        found_tool = Tool.objects.get(server=server, name=tool)
    except Tool.DoesNotExist:
        raise ArrivalError(UNKNOWN_TOOL) from None
    call_arguments = {} if arguments is None else arguments
    rules = list(Rule.objects.filter(tool=found_tool).order_by("pk"))
    with transaction.atomic():
        refusal = check_arguments(found_tool.arguments, call_arguments)
        if refusal == UNSTORABLE_CHARACTER:
            call_arguments = visible(call_arguments)
        if refusal is None and not found_requester.is_active:
            refusal = INACTIVE_REQUESTER
        if refusal is None and not can_see_target(
            found_requester, found_tool, call_arguments
        ):
            refusal = TARGET_NOT_VISIBLE
        rights_class = ""
        if refusal is None:
            outcome = evaluate_rules(
                rules,
                call_arguments,
                _used_up_budgets(rules),
                sends_data_out=found_tool.sends_data_out,
            )
            if can_make_call(found_requester, found_tool):
                rights_class = Call.RightsClass.WITHIN
            else:
                rights_class = Call.RightsClass.ABOVE
                if outcome.status == CallStatus.ACCEPTED:
                    outcome = RuleOutcome(
                        CallStatus.PENDING, outcome.rule, ABOVE_RIGHTS
                    )
            if outcome.status == CallStatus.ACCEPTED and not agent_has_right(
                found_agent, found_tool
            ):
                outcome = RuleOutcome(
                    CallStatus.ACCEPTED, outcome.rule, AGENT_WITHOUT_RIGHT
                )
        else:
            outcome = RuleOutcome(CallStatus.REFUSED, None, refusal)
        session, _ = AgentSession.objects.get_or_create(
            agent=found_agent, reference=session_reference
        )
        call = Call(
            agent=found_agent,
            requester=found_requester,
            tool=found_tool,
            tool_name=found_tool.name,
            server_name=found_tool.server,
            arguments=call_arguments,
            requester_message=visible_text(requester_message),
            justification=visible_text(justification),
            evidence=visible_text(evidence),
            session=session,
            origin_reference=origin_reference,
            rights_class=rights_class,
            status=outcome.status,
        )
        call.fingerprint = call.compute_fingerprint()
        call.save()
        cited = "" if outcome.rule is None else str(outcome.rule.pk)
        if call.status == CallStatus.ACCEPTED:
            Decision.objects.create(
                call=call,
                outcome=Decision.Outcome.ACCEPTED,
                rule=cited,
                fingerprint=call.fingerprint,
            )
        elif call.status == CallStatus.REFUSED and refusal is None:
            Decision.objects.create(
                call=call,
                outcome=Decision.Outcome.REFUSED,
                rule=cited,
                reason=REFUSED_BY_RULE,
            )
        AuditEntry.objects.create(
            call=call,
            old_status="",
            new_status=call.status,
            rule=cited,
            reason_code=outcome.reason_code,
            fingerprint=call.fingerprint if call.status == CallStatus.ACCEPTED else "",
        )
    return call
