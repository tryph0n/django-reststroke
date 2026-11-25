"""The decision of a person on a call that waits."""

from django.contrib.auth.models import AbstractUser
from django.db import transaction

from reststroke.models import AuditEntry, Call, Decision
from reststroke.rights import can_decide
from reststroke.statuses import CallStatus

# The user has no right to decide the calls to the tool of the call.
NO_RIGHT_TO_DECIDE = "no_right_to_decide"
# The call does not wait for a decision any more.
ALREADY_DECIDED = "already_decided"

_STATUS_OF_OUTCOME = {
    Decision.Outcome.ACCEPTED: CallStatus.ACCEPTED,
    Decision.Outcome.REFUSED: CallStatus.REFUSED,
}


class DecisionRefused(Exception):
    """A decision that reststroke refuses, with the code of the reason."""

    def __init__(self, reason_code: str) -> None:
        self.reason_code = reason_code
        super().__init__(reason_code)


def decide(call: Call, user: AbstractUser, outcome: str, reason: str = "") -> Decision:
    """Record the decision of the user on the call, and return it.

    The call is read again under a row lock, so of two decisions at the same
    time only one counts. The right is checked before the status. The status
    change, the decision and its audit entry are in one transaction (#18).

    A refused decision writes an audit entry with a reason code, then raises
    ``DecisionRefused``. A caller that runs inside its own transaction catches
    ``DecisionRefused``, else its rollback removes the entry.
    """
    new_status = _STATUS_OF_OUTCOME[outcome]
    with transaction.atomic():
        locked = Call.objects.select_for_update().get(pk=call.pk)
        if not can_decide(user, locked.tool):
            code = NO_RIGHT_TO_DECIDE
        elif locked.status != CallStatus.PENDING:
            code = ALREADY_DECIDED
        else:
            old_status = locked.status
            locked.status = new_status
            locked.save(update_fields=["status"])
            decision = Decision.objects.create(
                call=locked, outcome=outcome, decided_by=user, reason=reason
            )
            AuditEntry.objects.create(
                call=locked,
                actor=user,
                old_status=old_status,
                new_status=new_status,
            )
            return decision
        AuditEntry.objects.create(
            call=locked,
            actor=user,
            old_status=locked.status,
            new_status=locked.status,
            reason_code=code,
        )
    raise DecisionRefused(code)
