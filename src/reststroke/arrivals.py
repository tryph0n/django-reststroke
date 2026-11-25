"""The arrival of a tool call from a gate."""

from django.contrib.auth import get_user_model
from django.db import transaction

from reststroke.models import Agent, AgentSession, AuditEntry, Call, Tool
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
    """Store a call as pending and return it.

    The agent, the requester and the tool are looked up first. The session, the
    call and its audit entry are in one transaction (#18). An ``ArrivalError``
    stores nothing.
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
            arguments={} if arguments is None else arguments,
            requester_message=requester_message,
            justification=justification,
            evidence=evidence,
            session=session,
            origin_reference=origin_reference,
            status=CallStatus.PENDING,
        )
        call.fingerprint = call.compute_fingerprint()
        call.save()
        AuditEntry.objects.create(call=call, old_status="", new_status=call.status)
    return call
