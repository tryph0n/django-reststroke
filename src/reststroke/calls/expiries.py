"""The expiry of the calls that nobody decided before their deadline."""

from django.db import transaction
from django.utils import timezone

from reststroke.calls.decisions import DEADLINE_PASSED
from reststroke.models import AuditEntry, Call
from reststroke.statuses import CallStatus


def expire_calls() -> int:
    """Move each pending call past its deadline to "expired"; return how many.

    Each expired call gets an audit entry with no actor, the code
    ``deadline_passed`` and the fingerprint computed again; the gate then gets
    "no" with this code (#183). No decision is written: no rule and no person
    decides an expired call. Only a pending call expires: an accepted call
    that the agent does not send keeps its status.

    The calls are locked, and a call that another transaction holds, such as a
    decision, is skipped: the decision ends first, and if the call still
    waits, the next pass expires it. So a call gets one outcome.
    """
    with transaction.atomic():
        calls = list(
            Call.objects.select_for_update(skip_locked=True).filter(
                status=CallStatus.PENDING, deadline__lte=timezone.now()
            )
        )
        for call in calls:
            AuditEntry.objects.create(
                call=call,
                old_status=call.status,
                new_status=CallStatus.EXPIRED,
                reason_code=DEADLINE_PASSED,
                fingerprint=call.compute_fingerprint(),
            )
            call.status = CallStatus.EXPIRED
            call.save(update_fields=["status"])
    return len(calls)
