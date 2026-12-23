"""The emptying of the content of finished calls (#83).

``empty_content()`` is what the command ``empty_content`` runs: a host that must
not keep the content of a call for ever runs it on a schedule. reststroke never
runs it by itself. It empties the fields that ADR-003 lets empty: the arguments
(set to null), the message of the requester, the justification and the
evidence of a call, and the reason of each of its decisions. It marks the call
with ``Call.content_emptied_at`` so that nobody reads an empty field as a call
sent with no arguments. It deletes nothing: the audit stays complete, with the
origin reference, the requester, the people who decided and the times.

The cut is the one of the purge (``audit_purge.cut_for()``). A call is emptied
when it is final (refused, expired, or forwarded with an outcome), is not
emptied yet, has entries, and has none at the cut or later. A pending or an
accepted call keeps its content, because a decision and the forward compute its
fingerprint again from it. A refused call also keeps it while its session has a
pending call to the same server and tool, because the decision view of that
call shows the earlier refusals with their reasons.

Limit: a call that comes later in the same session, or that arrives during a
run, shows the earlier refusals with an empty reason, because the rule above
protects only at the time of the run.
"""

from datetime import datetime

from django.db import transaction
from django.db.models import Exists, OuterRef, Q, QuerySet
from django.utils import timezone

from reststroke.audit_purge import BATCH_SIZE, cut_for
from reststroke.models import AuditEntry, Call, Decision
from reststroke.statuses import CallStatus


def _to_empty(cut: datetime) -> QuerySet:
    """Return the final calls with content, with no entry at the cut or later.

    A call with no entry stays, so the cut has no entry to compare with.
    """
    entries = AuditEntry.objects.filter(call=OuterRef("pk"))
    pending_after_it = Call.objects.filter(
        session=OuterRef("session"),
        server_name=OuterRef("server_name"),
        tool_name=OuterRef("tool_name"),
        status=CallStatus.PENDING,
    )
    final = Q(status__in=(CallStatus.REFUSED, CallStatus.EXPIRED)) | (
        Q(status=CallStatus.FORWARDED) & ~Q(outcome="")
    )
    held_by_a_pending_call = Q(status=CallStatus.REFUSED) & Exists(pending_after_it)
    return (
        Call.objects.filter(final, content_emptied_at__isnull=True)
        .filter(Exists(entries), ~Exists(entries.filter(created_at__gte=cut)))
        .filter(~held_by_a_pending_call)
    )


def empty_content(
    retention_days: object,
    now: datetime | None = None,
    counts: dict[str, int] | None = None,
) -> dict[str, int]:
    """Empty the content of the finished calls whose last entry is before the cut.

    A batch locks its calls and skips the calls that another transaction holds,
    then reads them again under the lock, because a write that committed in
    between can have changed what holds a call (an entry after the cut, a
    pending call of its session). It empties the calls, their decisions and
    their mark in one transaction, so a run that stops leaves no call marked
    whose fields or decisions keep their content, and the next run goes on.

    Args:
        retention_days: See ``audit_purge.cut_for()``.
        now: The current time; ``timezone.now()`` when empty.
        counts: A dict that the run fills, so that a caller keeps the counts of
            the batches that committed when the run raises.

    Returns:
        The number of calls and of decisions emptied, as ``call`` and
        ``decision``.

    Raises:
        InvalidRetention: When the retention is not valid; nothing is emptied.
    """
    now = now or timezone.now()
    cut = cut_for(retention_days, now)
    counts = {} if counts is None else counts
    counts.update(call=0, decision=0)
    candidates = _to_empty(cut)
    left_out: set[int] = set()
    while True:
        with transaction.atomic():
            locked = list(
                candidates.exclude(pk__in=left_out)
                .select_for_update(skip_locked=True)
                .order_by("pk")
                .values_list("pk", flat=True)[:BATCH_SIZE]
            )
            if not locked:
                return counts
            pks = list(candidates.filter(pk__in=locked).values_list("pk", flat=True))
            left_out.update(set(locked) - set(pks))
            decisions = Decision.objects.filter(call__in=pks).update(reason="")
            emptied = Call.objects.filter(pk__in=pks).update(
                arguments=None,
                requester_message="",
                justification="",
                evidence="",
                content_emptied_at=now,
            )
        counts["call"] += emptied
        counts["decision"] += decisions
