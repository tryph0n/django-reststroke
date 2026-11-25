"""The arrival of a tool call from a gate."""

from django.contrib.auth import get_user_model
from django.db import transaction

from reststroke.models import (
    Agent,
    AgentSession,
    AuditEntry,
    Call,
    Decision,
    Rule,
    Tool,
)
from reststroke.rules import REFUSED_BY_RULE, evaluate_rules
from reststroke.statuses import CallStatus

# No agent has this name.
UNKNOWN_AGENT = "unknown_agent"
# No user has this user name.
UNKNOWN_REQUESTER = "unknown_requester"
# No tool has this server and name.
UNKNOWN_TOOL = "unknown_tool"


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
    the tool give the status (no rule waits for a person). The session, the
    call, the decision of an accept or refuse rule and the audit entry are in
    one transaction (#18). An ``ArrivalError`` stores nothing.
    """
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
    outcome = evaluate_rules(
        list(Rule.objects.filter(tool=found_tool).order_by("pk")),
        call_arguments,
        sends_data_out=found_tool.sends_data_out,
    )
    with transaction.atomic():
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
            requester_message=requester_message,
            justification=justification,
            evidence=evidence,
            session=session,
            origin_reference=origin_reference,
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
        elif call.status == CallStatus.REFUSED:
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
