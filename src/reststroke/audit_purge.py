"""The purge of the old audit records (#559).

The audit keeps each record, and its models refuse every delete. A host that
must keep its records for a limited time runs the command ``purge_audit``,
which calls ``purge_audit()`` here. reststroke never runs it by itself.

The cut is midnight (``TIME_ZONE``) that many days before the current day, so
a run never removes a record of the current day: the daily limit and the daily
budget of the rules count those. This module removes the records of the models
other than ``AuditEntry``. These stay, because a read of the audit or an
arrival needs them: the version in force of each rule, each version replaced
after the cut, each version that a kept record cites (by rule and number), and
the last review of each tool.
"""

import logging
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
from reststroke.utils.days import day_of, midnight_of

logger = logging.getLogger(__name__)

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
        for model, rule, version in (
            (AuditEntry, "rule", "rule_version"),
            (Decision, "rule", "rule_version"),
            (RuleActivation, "rule", "rule_version"),
            (RuleRemoval, "rule", "rule_version"),
            (Call, "level_rule", "level_rule_version"),
            (Call, "approvals_rule", "approvals_rule_version"),
        )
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
        Q(created_at__gt=OuterRef("created_at"))
        | Q(created_at=OuterRef("created_at"), pk__gt=OuterRef("pk"))
    )
    return ToolReview.objects.filter(created_at__lt=cut).filter(
        Q(tool__isnull=True) | Exists(later)
    )


def _remove(queryset: QuerySet) -> int:
    """Delete the rows of ``queryset``, one short transaction for each batch.

    Each batch locks its rows and skips the rows that another run locks, so two
    runs never delete the same row and none waits for the other. A run that
    stops between two batches leaves only whole batches deleted.
    """
    removed = 0
    while True:
        with transaction.atomic():
            batch = list(
                queryset.select_for_update(skip_locked=True)
                .order_by("pk")
                .values_list("pk", flat=True)[:BATCH_SIZE]
            )
            if not batch:
                return removed
            with _allow_purge():
                removed += queryset.model.objects.filter(pk__in=batch).delete()[0]


def purge_audit(retention_days: object, now: datetime | None = None) -> dict[str, int]:
    """Remove the old records of each audit model that cites no call.

    Args:
        retention_days: See ``cut_for()``.
        now: The current time; ``timezone.now()`` when empty.

    Returns:
        The number of records removed, by model name.

    Raises:
        InvalidRetention: When the retention is not valid; nothing is removed.
    """
    cut = cut_for(retention_days, now or timezone.now())
    counts = {
        model._meta.model_name: _remove(model.objects.filter(created_at__lt=cut))
        for model in _PLAIN_MODELS
    }
    counts["toolreview"] = _remove(_old_reviews(cut))
    # The versions go last: the removal of the records above frees some.
    counts["ruleversion"] = _remove(_old_versions(cut))
    return counts
