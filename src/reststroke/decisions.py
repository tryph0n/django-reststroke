"""The decision of a person on a call that waits."""

from django.contrib.auth.models import AbstractUser
from django.db import transaction

from reststroke.models import AuditEntry, Call, Decision
from reststroke.rights import can_decide, can_decide_own_call
from reststroke.statuses import CallStatus

# The user has no right to decide the calls to the tool of the call.
NO_RIGHT_TO_DECIDE = "no_right_to_decide"
# The tool reserves the decision of one's own call to a right that the user lacks.
OWN_CALL_RESERVED = "own_call_reserved"
# The call does not wait for a decision any more.
ALREADY_DECIDED = "already_decided"
# The fingerprint sent differs from the stored call, or the stored call differs
# from the call that arrived and an acceptance is asked.
FINGERPRINT_MISMATCH = "fingerprint_mismatch"

_STATUS_OF_OUTCOME = {
    Decision.Outcome.ACCEPTED: CallStatus.ACCEPTED,
    Decision.Outcome.REFUSED: CallStatus.REFUSED,
}


class DecisionRefused(Exception):
    """A decision that reststroke refuses, with the code of the reason."""

    def __init__(self, reason_code: str) -> None:
        self.reason_code = reason_code
        super().__init__(reason_code)


def decide(
    call: Call,
    user: AbstractUser,
    outcome: str,
    reason: str = "",
    *,
    fingerprint: str,
) -> Decision:
    """Record the decision of the user on the call, and return it.

    The call is read again under a row lock, so of two decisions at the same
    time only one counts. The right is checked before the status, the status
    before the fingerprint. The requester of the call decides it like any
    other person, unless the tool reserves the decision of one's own call to a
    right that they lack (#179). The status change, the decision and its audit entry
    are in one transaction (#18).

    ``fingerprint`` is the fingerprint of what the person saw. It must equal
    the fingerprint computed again from the locked call; an acceptance also
    needs the stored call to have the fingerprint of its arrival, because the
    gate forwards the call that it holds. An acceptance stores the fingerprint
    in its decision; every audit entry carries the computed fingerprint.

    A refused decision writes an audit entry with a reason code, then raises
    ``DecisionRefused``. A caller that runs inside its own transaction catches
    ``DecisionRefused``, else its rollback removes the entry.
    """
    new_status = _STATUS_OF_OUTCOME[outcome]
    with transaction.atomic():
        locked = Call.objects.select_for_update().get(pk=call.pk)
        computed = locked.compute_fingerprint()
        if not can_decide(user, locked.tool):
            code = NO_RIGHT_TO_DECIDE
        elif locked.requester_id == user.pk and not can_decide_own_call(
            user, locked.tool
        ):
            code = OWN_CALL_RESERVED
        elif locked.status != CallStatus.PENDING:
            code = ALREADY_DECIDED
        elif fingerprint != computed or (
            outcome == Decision.Outcome.ACCEPTED and locked.fingerprint != computed
        ):
            code = FINGERPRINT_MISMATCH
        else:
            old_status = locked.status
            locked.status = new_status
            locked.save(update_fields=["status"])
            decision = Decision.objects.create(
                call=locked,
                outcome=outcome,
                decided_by=user,
                reason=reason,
                fingerprint=computed if outcome == Decision.Outcome.ACCEPTED else "",
            )
            AuditEntry.objects.create(
                call=locked,
                actor=user,
                old_status=old_status,
                new_status=new_status,
                fingerprint=computed,
            )
            return decision
        AuditEntry.objects.create(
            call=locked,
            actor=user,
            old_status=locked.status,
            new_status=locked.status,
            reason_code=code,
            fingerprint=computed,
        )
    raise DecisionRefused(code)
