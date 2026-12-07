"""The outcome of a forwarded call: the report of the gate, or "unknown" (#185).

A forwarded call gets one outcome. The gate reports "succeeded" or "failed"
(a tool error) after the tool answers. A report counts only within the delay
after the forward, ``RESTSTROKE_OUTCOME_SECONDS`` (one hour when unset). After
the delay, the scheduled pass gives "unknown" to each forwarded call with no
outcome. The delay starts at the audit entry of the forward.

Both sides lock the row of the call and check it under the lock: a report
stores nothing on a call that has an outcome, and the pass skips a call that a
report holds and takes only calls with no outcome. Each side checks the delay
at its own time and the two checks are opposite (a report before the end, the
pass at or after it), so a call never gets two outcomes.
"""

from datetime import datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone

from reststroke.models import AuditEntry, Call
from reststroke.statuses import CallStatus

# How long after the forward a report counts when RESTSTROKE_OUTCOME_SECONDS is
# unset.
DEFAULT_OUTCOME_SECONDS = 60 * 60

# The outcomes that the gate reports. Only reststroke gives "unknown".
REPORTED_OUTCOMES = (Call.Outcome.SUCCEEDED, Call.Outcome.FAILED)


def _end_of_reports(now: datetime) -> datetime:
    """Return the forward time before which a report no longer counts at ``now``."""
    seconds = getattr(settings, "RESTSTROKE_OUTCOME_SECONDS", DEFAULT_OUTCOME_SECONDS)
    return now - timedelta(seconds=seconds)


def report_outcome(call_id: str, outcome: str) -> tuple[Call, bool]:
    """Store the outcome that the gate reports for a forwarded call.

    Return the call and whether the outcome was stored. It is stored only on a
    forwarded call with no outcome, within the delay after its forward. Else
    nothing changes. ``outcome`` is one of ``REPORTED_OUTCOMES``.

    ``Call.DoesNotExist`` or ``ValueError`` tells that no call has this
    identifier.
    """
    with transaction.atomic():
        call = Call.objects.select_for_update().get(pk=call_id)
        if call.status != CallStatus.FORWARDED or call.outcome:
            return call, False
        forwarded_at = call.audit_entries.get(
            new_status=CallStatus.FORWARDED
        ).created_at
        if forwarded_at <= _end_of_reports(timezone.now()):
            return call, False
        call.outcome = outcome
        call.save(update_fields=["outcome"])
        return call, True


def give_unknown_outcomes() -> int:
    """Give "unknown" to each forwarded call with no report within the delay.

    Return how many calls got it. No audit entry is written: the status does
    not change.
    """
    late = AuditEntry.objects.filter(
        call=OuterRef("pk"),
        new_status=CallStatus.FORWARDED,
        created_at__lte=_end_of_reports(timezone.now()),
    )
    with transaction.atomic():
        calls = list(
            Call.objects.select_for_update(skip_locked=True).filter(
                Exists(late), status=CallStatus.FORWARDED, outcome=""
            )
        )
        for call in calls:
            call.outcome = Call.Outcome.UNKNOWN
            call.save(update_fields=["outcome"])
    return len(calls)
