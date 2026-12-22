"""The purge of the old audit records (#559).

The models of the audit refuse every delete, except in a run of the command
``purge_audit``, which calls ``purge_audit()`` here: a host that must keep its
records for a limited time runs it. reststroke never runs it by itself.

The cut is midnight (``TIME_ZONE``) that many days before the current day, so
a run never removes a record of the current day: the daily limit and the daily
budget of the rules count those. This module removes each old record, and an
old call with all its entries and decisions. These stay, because a read of the
audit or an arrival needs them: the pending calls, the forwarded calls that wait
for their outcome, each call with an entry at the cut or later (with all its
entries and decisions), the version in force of each rule, each version
replaced after the cut, each version that a kept record cites (by rule and
number), and the last review of each tool.

Limit: a read of a call in the milliseconds when a run removes it can give a
server error, because the call is gone between two queries of the read (the
GET answer of the gate interface, ``views.py``, and ``refusal_of()`` in
``calls/arrivals.py``); the next read answers as for an unknown call.
"""

from datetime import UTC, datetime, timedelta

from django.db import transaction
from django.db.models import Exists, OuterRef, Q, QuerySet, Subquery
from django.utils import timezone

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
    TeamManagerEntry,
    ToolApprovalsEntry,
    ToolMarkEntry,
    ToolReview,
)
from reststroke.models.base import _allow_purge
from reststroke.statuses import CallStatus
from reststroke.tools.reviews import reviews_after
from reststroke.utils.days import day_of, midnight_of

BATCH_SIZE = 500

# The models with no keep rule: each record before the cut goes.
_PLAIN_MODELS = (
    ToolMarkEntry,
    ToolApprovalsEntry,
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


class InvalidRetention(ValueError):
    """Raised when the retention is not a whole number of days that a date holds."""


def cut_for(retention_days: object, now: datetime) -> datetime:
    """Return the cut: midnight, ``retention_days`` days before the day of ``now``.

    Args:
        retention_days: A whole number of days, 0 included. A boolean, a text,
            a negative number or a number too large for a date is refused.
        now: The current time.

    Returns:
        The aware time before which a record is old.

    Raises:
        InvalidRetention: When the retention is not valid.
    """
    if isinstance(retention_days, bool) or not isinstance(retention_days, int):
        raise InvalidRetention("The retention must be a whole number of days.")
    if retention_days < 0:
        raise InvalidRetention("The retention cannot be negative.")
    try:
        cut = midnight_of(day_of(now) - timedelta(days=retention_days))
        cut.astimezone(UTC)
    except OverflowError as error:
        raise InvalidRetention("The retention is too large for a date.") from error
    return cut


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


def _old_calls(cut: datetime) -> QuerySet:
    """Return the calls that go: final or accepted, with no entry at the cut or later.

    An ended call is refused, expired, or forwarded with an outcome; an
    accepted call goes too, because it is not sent. A pending call and a
    forwarded call with no outcome stay: the answers and the pages
    read them. A call with no entry stays too, so the cut has no entry to
    compare with.
    """
    entries = AuditEntry.objects.filter(call=OuterRef("pk"))
    ended_or_accepted = Q(
        status__in=(CallStatus.REFUSED, CallStatus.EXPIRED, CallStatus.ACCEPTED)
    )
    with_outcome = Q(status=CallStatus.FORWARDED) & ~Q(outcome="")
    return Call.objects.filter(ended_or_accepted | with_outcome).filter(
        Exists(entries), ~Exists(entries.filter(created_at__gte=cut))
    )


def _remove_calls(cut: datetime, counts: dict[str, int]) -> None:
    """Delete the old calls with their entries and decisions, one transaction each batch.

    A batch locks its calls and skips the calls that another transaction holds
    (a decision, a send, the refusal of the open calls of an agent, another
    run). It then reads the calls again under the lock, because a write that
    committed in between can have added an entry after the cut: such a call
    stays. A write that waits for the lock of a removed call finds no call.
    The entries and the decisions go before the call, because they cite it.
    A run that stops between two batches leaves no call without its entries.

    ``counts`` gets the number removed, by model name, after each batch that
    committed: a batch that fails adds nothing.
    """
    for model in (AuditEntry, Decision, Call):
        counts[model._meta.model_name] = 0
    old = _old_calls(cut)
    left_out: set[int] = set()
    while True:
        with transaction.atomic():
            locked = list(
                old.exclude(pk__in=left_out)
                .select_for_update(skip_locked=True)
                .order_by("pk")
                .values_list("pk", flat=True)[:BATCH_SIZE]
            )
            if not locked:
                return
            pks = list(old.filter(pk__in=locked).values_list("pk", flat=True))
            left_out.update(set(locked) - set(pks))
            with _allow_purge():
                removed = {
                    model._meta.model_name: model.objects.filter(call__in=pks).delete()[
                        0
                    ]
                    for model in (AuditEntry, Decision)
                }
                removed["call"] = Call.objects.filter(pk__in=pks).delete()[0]
        for name, count in removed.items():
            counts[name] += count


def _remove(queryset: QuerySet, counts: dict[str, int]) -> None:
    """Delete the rows of ``queryset``, one short transaction for each batch.

    ``counts`` gets the number removed, by model name, after each batch that
    committed: a batch that fails adds nothing.

    Each batch locks its rows and skips the rows that another run locks, so two
    runs never delete the same row and none waits for the other. A run that
    stops between two batches leaves only whole batches deleted.
    """
    name = queryset.model._meta.model_name
    counts[name] = 0
    while True:
        with transaction.atomic():
            batch = list(
                queryset.select_for_update(skip_locked=True)
                .order_by("pk")
                .values_list("pk", flat=True)[:BATCH_SIZE]
            )
            if not batch:
                return
            with _allow_purge():
                removed = queryset.model.objects.filter(pk__in=batch).delete()[0]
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
    cut = cut_for(retention_days, now or timezone.now())
    counts = {} if counts is None else counts
    _remove_calls(cut, counts)
    for model in _PLAIN_MODELS:
        _remove(model.objects.filter(created_at__lt=cut), counts)
    _remove(_old_reviews(cut), counts)
    # The versions go last: the removal of the records above frees some.
    _remove(_old_versions(cut), counts)
    return counts
