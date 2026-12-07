"""The forward of an accepted call to its tool."""

from django.db import transaction

from reststroke.calls.arrivals import (
    INACTIVE_REQUESTER,
    REQUESTER_LEFT_LIST,
    waiting_deadline,
)
from reststroke.calls.decisions import FINGERPRINT_MISMATCH
from reststroke.models import AuditEntry, Call, Decision
from reststroke.rights import (
    DECLARATION_CHANGED,
    REQUESTER_RIGHT_LOST,
    TOOL_REMOVED,
    can_make_call,
    decision_refusal,
    target_refusal,
)
from reststroke.statuses import CallStatus
from reststroke.utils.declaration import check_arguments


def _rights_refusal(call: Call, accepted: Decision) -> str | None:
    """Return the code that bars the forward of the accepted call, or None.

    The checks run in this order: the list of the agent still names the
    requester (``REQUESTER_LEFT_LIST``), the tool still exists
    (``TOOL_REMOVED``), the arguments still match its declaration
    (``DECLARATION_CHANGED``), the requester is active (``INACTIVE_REQUESTER``),
    the requester of a call that is not above their rights can still make calls
    to the tool (``REQUESTER_RIGHT_LOST``), the person who accepted can still
    decide the call (``decision_refusal()``), and last the requester can still
    see each target (``target_refusal()``). The list comes first, as at the
    arrival, so the answer for a requester whom the list no longer names
    depends on no other check. It catches a change of the list that
    ``reststroke.agent_lists`` did not refuse: a write that skips its signals,
    or a race with an arrival (#267). The tool and the declaration come next,
    because the other checks need them. The function of the host runs last,
    only when all the rights hold. Each check reads the database: no cache.
    """
    # Reads the agent row and the rows of its list, and locks none of them: the
    # forward holds only the lock of the call, the last in the lock order.
    if not call.agent.may_act_for(call.requester):
        return REQUESTER_LEFT_LIST
    tool = call.tool
    if tool is None:
        return TOOL_REMOVED
    if check_arguments(tool.arguments, call.arguments) is not None:
        return DECLARATION_CHANGED
    requester = call.requester
    if not requester.is_active:
        return INACTIVE_REQUESTER
    if call.rights_class != Call.RightsClass.ABOVE and not can_make_call(
        requester, tool
    ):
        return REQUESTER_RIGHT_LOST
    if accepted.decided_by is not None:
        refusal = decision_refusal(accepted.decided_by, call)
        if refusal is not None:
            return refusal
    return target_refusal(requester, tool, call.arguments)


def forward_call(call_id: str) -> tuple[Call, bool]:
    """Mark an accepted call as forwarded when it is unchanged and its rights hold.

    Return the call and whether this forward passed it to its tool.

    The call is read under a row lock, so of two forwards at the same time only
    one passes. An accepted call whose fingerprint, computed again, is the
    fingerprint of its last accepted decision has its rights checked again
    (``_rights_refusal()``). It becomes FORWARDED when they hold, and REFUSED
    with an audit entry that has the reason code when they do not. No rule and
    no person decides this refusal, so it has no decision, as a refusal at
    entry. An accepted call that differs waits again (PENDING) with an audit
    entry that has a reason code and the fingerprint that the forward compared.
    If it has no deadline, because a rule accepted it at arrival, it gets one in
    the same step, from its arrival time as at arrival (#211). The stored
    fingerprint stays the fingerprint of the arrival, so a person can refuse the
    call but not accept it. A call in another status is not changed and gets no
    entry.

    ``Call.DoesNotExist`` or ``ValueError`` tells that no call has this
    identifier.
    """
    with transaction.atomic():
        locked = Call.objects.select_for_update().get(pk=call_id)
        if locked.status != CallStatus.ACCEPTED:
            return locked, False
        computed = locked.compute_fingerprint()
        accepted = locked.decisions.filter(outcome=Decision.Outcome.ACCEPTED).last()
        if accepted is not None and accepted.fingerprint == computed:
            code = _rights_refusal(locked, accepted)
            if code is None:
                new_status = CallStatus.FORWARDED
                code = ""
            else:
                new_status = CallStatus.REFUSED
        else:
            new_status = CallStatus.PENDING
            code = FINGERPRINT_MISMATCH
        AuditEntry.objects.create(
            call=locked,
            old_status=locked.status,
            new_status=new_status,
            reason_code=code,
            fingerprint=computed,
        )
        locked.status = new_status
        if new_status == CallStatus.PENDING and locked.deadline is None:
            locked.deadline = waiting_deadline(locked)
        locked.save(update_fields=["status", "deadline"])
        return locked, new_status == CallStatus.FORWARDED
