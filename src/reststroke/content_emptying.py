"""The emptying of the content of finished calls.

``empty_content()`` is what the command ``empty_content`` runs: a host that must
not keep the content of a call for ever runs it on a schedule. reststroke never
runs it by itself. It empties the fields that ADR-003 lets empty: the arguments
(set to null), the message of the requester, the justification and the
evidence of a call, and the text that a person wrote in each of its decisions
(a refusal by a person keeps the code of its reason, and a decision by a rule
keeps its fixed code ``refused_by_rule``). It marks the call with
``Call.content_emptied_at`` so that nobody reads an empty field as a call sent
with no arguments. It deletes nothing: the audit stays complete, with the
origin reference, the requester, the people who decided and the times.

The cut is the one of the purge (``retention.cut_for()``). A call is emptied
when it is final (refused, expired, or forwarded with an outcome), is not
emptied yet, has entries, has none at the cut or later, and has no deadline
after the current time, because the gate reads the code of the refusal until
then, and the purge has the same rule. A pending or an
accepted call keeps its content, because a decision and the forward compute its
fingerprint again from it. A refused call also keeps it while its session has a
pending call to the same server and tool, because the decision view of that
call shows the earlier refusals with their reasons.

Limit: a call that comes later in the same session, or that arrives during a
run, shows the earlier refusals without their details, because the rule above
protects only at the time of the run.
"""

from datetime import datetime

from django.db.models import Exists, OuterRef, Q, QuerySet
from django.utils import timezone

from reststroke import retention
from reststroke.models import Call, Decision
from reststroke.retention import cut_for, deadline_over, with_entries_all_before
from reststroke.statuses import CallStatus


def _to_empty(cut: datetime, now: datetime) -> QuerySet:
    """Return the final calls with content, whose last entry is before the cut.

    A call whose deadline is after ``now`` stays: the gate still reads the code
    of its refusal (``views._answer_body``).
    """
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
    return with_entries_all_before(
        Call.objects.filter(final, deadline_over(now), content_emptied_at__isnull=True),
        cut,
    ).filter(~held_by_a_pending_call)


def empty_content(
    retention_days: object,
    now: datetime | None = None,
    counts: dict[str, int] | None = None,
) -> dict[str, int]:
    """Empty the content of the finished calls whose last entry is before the cut.

    The batches lock their calls and read them again under the lock (see
    ``retention.in_locked_batches()``), because a write that committed in
    between can have changed what holds a call (an entry after the cut, a
    pending call of its session). A batch empties the calls, the texts that a
    person wrote and the mark in one transaction, so a run that stops leaves no
    call marked whose fields or decisions keep their content, and the next run
    goes on. The code of a reason is not content and stays: ``reason_code`` for a
    person, ``refused_by_rule`` for a rule. The decision says whether a rule or a
    person made it, not its text: a person can type ``refused_by_rule``.

    Args:
        retention_days: See ``retention.cut_for()``.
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

    def empty(pks: list[int]) -> tuple[int, int]:
        decisions = Decision.objects.filter(call__in=pks, rule="").update(reason="")
        calls = Call.objects.filter(pk__in=pks).update(
            arguments=None,
            requester_message="",
            justification="",
            evidence="",
            content_emptied_at=now,
        )
        return calls, decisions

    for calls, decisions in retention.in_locked_batches(_to_empty(cut, now), empty):
        counts["call"] += calls
        counts["decision"] += decisions
    return counts
