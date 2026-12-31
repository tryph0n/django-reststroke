"""The purge of the old audit records.

The models of the audit refuse every delete, except in a run of the command
``purge_audit``, which calls ``purge_audit()`` here: a host that must keep its
records for a limited time runs it. reststroke never runs it by itself.

The cut is midnight (``TIME_ZONE``) that many days before the current day, so
a run never removes a record of the current day: the daily limit and the daily
budget of the rules count those. This module removes each old record, and an
old call with all its entries and decisions. These stay, because a read of the
audit or an arrival needs them: the pending calls, each call whose deadline is
after the run (the gate still reads it), the forwarded calls that wait for their
outcome, each call with an entry at the cut or later (with all its entries and
decisions), the version in force of each rule, each version replaced after the
cut, each version that a kept record cites (by rule and number), and the last
review of each tool. It also removes the runs of the scheduled jobs
(``ScheduledJobRun``) that started before the cut, except the last successful
run of each job.

Limit: a read of a call in the milliseconds when a run removes it can give a
server error, because the call is gone between two queries of the read (the
GET answer of the gate interface, ``views.py``, and ``refusal_of()`` in
``calls/arrivals.py``); the next read answers as for an unknown call.
"""

from datetime import datetime

from django.db.models import Exists, OuterRef, Q, QuerySet, Subquery
from django.utils import timezone

from reststroke import retention
from reststroke.models import (
    AgentStateEntry,
    AuditEntry,
    Call,
    Decision,
    DecisionRightEntry,
    GroupMembershipEntry,
    PersonStatusEntry,
    Rule,
    RuleActivation,
    RuleRemoval,
    RuleVersion,
    ScheduledJobRun,
    TeamManagerEntry,
    ToolApprovalsEntry,
    ToolMainArgumentEntry,
    ToolMarkEntry,
    ToolReview,
)
from reststroke.models.base import _allow_purge
from reststroke.retention import cut_for, with_entries_all_before
from reststroke.statuses import CallStatus
from reststroke.tools.reviews import reviews_after

# The models with no keep rule: each record before the cut goes.
_PLAIN_MODELS = (
    ToolMarkEntry,
    ToolApprovalsEntry,
    ToolMainArgumentEntry,
    RuleActivation,
    RuleRemoval,
    DecisionRightEntry,
    GroupMembershipEntry,
    PersonStatusEntry,
    TeamManagerEntry,
    AgentStateEntry,
)


# The (model, rule field, version field) of each record that cites a rule version.
_CITING = (
    (AuditEntry, "rule", "rule_version"),
    (Decision, "rule", "rule_version"),
    (RuleActivation, "rule", "rule_version"),
    (RuleRemoval, "rule", "rule_version"),
    (Call, "level_rule", "level_rule_version"),
    (Call, "approvals_rule", "approvals_rule_version"),
)


def _old_versions(cut: datetime) -> QuerySet:
    """Return the versions that nothing keeps: old, replaced before the cut, not cited."""
    in_force = Rule.objects.filter(in_force__isnull=False).values("in_force")
    next_at = Subquery(
        RuleVersion.objects.filter(rule=OuterRef("rule"), number__gt=OuterRef("number"))
        .order_by("number")
        .values("created_at")[:1]
    )
    cited = [
        model.objects.filter(**{rule: OuterRef("rule"), version: OuterRef("number")})
        for model, rule, version in _CITING
    ]
    old = (
        RuleVersion.objects.filter(created_at__lt=cut)
        .exclude(pk__in=in_force)
        .annotate(next_at=next_at)
        .filter(Q(next_at__isnull=True) | Q(next_at__lt=cut))
    )
    for citing in cited:
        old = old.filter(~Exists(citing))
    return old


def _old_reviews(cut: datetime) -> QuerySet:
    """Return the reviews before the cut that a later review of the same tool follows."""
    later = ToolReview.objects.filter(tool=OuterRef("tool")).filter(
        reviews_after(OuterRef("created_at"), OuterRef("pk"))
    )
    return ToolReview.objects.filter(created_at__lt=cut).filter(
        Q(tool__isnull=True) | Exists(later)
    )


def _old_runs(cut: datetime) -> QuerySet:
    """Return the runs that started before the cut, except the last successful run of each job.

    The warning of a late job reads that run, so it stays: a retention of
    0 days would else remove it each night.
    """
    last_success = (
        ScheduledJobRun.objects.filter(
            job=OuterRef("job"), result=ScheduledJobRun.RunResult.SUCCEEDED
        )
        .order_by("-started_at", "-pk")
        .values("pk")[:1]
    )
    return ScheduledJobRun.objects.filter(started_at__lt=cut).exclude(
        pk__in=Subquery(last_success)
    )


def _old_calls(cut: datetime, now: datetime) -> QuerySet:
    """Return the calls that go: final or accepted, with no entry at the cut or later.

    An ended call is refused, expired, or forwarded with an outcome; an
    accepted call goes too, because it is not sent. A pending call and a
    forwarded call with no outcome stay: the answers and the pages
    read them. A call with no entry stays too, so the cut has no entry to
    compare with. A call whose deadline is after ``now`` stays: the gate still
    reads it (``retention.deadline_over()``).
    """
    ended_or_accepted = Q(
        status__in=(CallStatus.REFUSED, CallStatus.EXPIRED, CallStatus.ACCEPTED)
    )
    with_outcome = Q(status=CallStatus.FORWARDED) & ~Q(outcome="")
    return with_entries_all_before(
        Call.objects.filter(
            ended_or_accepted | with_outcome, retention.deadline_over(now)
        ),
        cut,
    )


def _remove_calls(cut: datetime, now: datetime, counts: dict[str, int]) -> None:
    """Delete the old calls with their entries and decisions, one transaction each batch.

    The batches lock their calls and read them again under the lock (see
    ``retention.in_locked_batches()``): a call that a decision, a send, the refusal of the
    open calls of an agent or another run holds is skipped, and a call that got
    an entry after the cut stays. A write that waits for the lock of a removed
    call finds no call. The entries and the decisions go before the call,
    because they cite it. A run that stops between two batches leaves no call
    without its entries.

    ``counts`` gets the number removed, by model name, after each batch that
    committed: a batch that fails adds nothing.
    """
    for model in (AuditEntry, Decision, Call):
        counts[model._meta.model_name] = 0

    def delete(pks: list[int]) -> dict[str, int]:
        with _allow_purge():
            removed = {
                model._meta.model_name: model.objects.filter(call__in=pks).delete()[0]
                for model in (AuditEntry, Decision)
            }
            removed["call"] = Call.objects.filter(pk__in=pks).delete()[0]
        return removed

    for removed in retention.in_locked_batches(_old_calls(cut, now), delete):
        for name, count in removed.items():
            counts[name] += count


def _remove(queryset: QuerySet, counts: dict[str, int]) -> None:
    """Delete the rows of ``queryset``, one short transaction for each batch.

    ``counts`` gets the number removed, by model name, after each batch that
    committed: a batch that fails adds nothing.

    Each batch locks its rows and skips the rows that another run locks, so two
    runs never delete the same row and none waits for the other. It reads them
    again under the lock (``retention.in_locked_batches()``). A run that
    stops between two batches leaves only whole batches deleted.
    """
    name = queryset.model._meta.model_name
    counts[name] = 0

    def delete(pks: list[int]) -> int:
        with _allow_purge():
            return queryset.model.objects.filter(pk__in=pks).delete()[0]

    for removed in retention.in_locked_batches(queryset, delete):
        counts[name] += removed


def purge_audit(
    retention_days: object,
    now: datetime | None = None,
    counts: dict[str, int] | None = None,
) -> dict[str, int]:
    """Remove the old calls with their entries and decisions, then the old records.

    Args:
        retention_days: See ``cut_for()``.
        now: The current time; ``timezone.now()`` when empty.
        counts: A dict that the run fills, so that a caller keeps the counts of
            the batches that committed when the run raises.

    Returns:
        The number of records removed, by model name.

    Raises:
        InvalidRetention: When the retention is not valid; nothing is removed.
    """
    now = now or timezone.now()
    cut = cut_for(retention_days, now)
    counts = {} if counts is None else counts
    _remove_calls(cut, now, counts)
    for model in _PLAIN_MODELS:
        _remove(model.objects.filter(created_at__lt=cut), counts)
    _remove(_old_reviews(cut), counts)
    # The versions go last: the removal of the records above frees some.
    _remove(_old_versions(cut), counts)
    _remove(_old_runs(cut), counts)
    return counts
