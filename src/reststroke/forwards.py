"""The forward of an accepted call to its tool."""

from django.db import transaction

from reststroke.arrivals import waiting_deadline
from reststroke.decisions import FINGERPRINT_MISMATCH
from reststroke.models import AuditEntry, Call, Decision
from reststroke.statuses import CallStatus


def forward_call(call_id: str) -> tuple[Call, bool]:
    """Mark an accepted call as forwarded when it is unchanged.

    Return the call and whether this forward passed it to its tool.

    The call is read under a row lock, so of two forwards at the same time only
    one passes. An accepted call whose fingerprint, computed again, is the
    fingerprint of its last accepted decision becomes FORWARDED. An accepted
    call that differs waits again (PENDING) with an audit entry that has a
    reason code and the fingerprint that the forward compared. If it has no
    deadline, because a rule accepted it at arrival, it gets one in the same
    step, from its arrival time as at arrival (#211). The stored fingerprint
    stays the fingerprint of the arrival, so a person can refuse the call but
    not accept it. A call in another status is not changed and gets no entry.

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
            new_status = CallStatus.FORWARDED
            code = ""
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
