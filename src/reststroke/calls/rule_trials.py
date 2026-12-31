"""What a rule on trial would have done with the calls of its tool, and who may know it.

A rule on trial (the mode "observation") decides nothing: each arrival that it
matches, or that it cannot compare, writes one audit entry with a code of
``ALL_OBSERVATION_CODES``. A call that it does not match writes none, so the
total comes from the calls.

A person who writes the rules of the tool reads every call. A person who only
decides reads the calls that they may open, in the numbers as in the table: the
page shows the condition of the rule, and a condition beside a hidden call tells
an argument of that call.

For such a person, the calls that they may open are found by groups
(``calls_open_to()``). A rule that gives a level above theirs, by an argument with
several hundred values, makes too many groups to answer in a second: they then get
no numbers.

The audit cites a rule by a text and a number with no index, so each read goes
over the calls of the tool once or twice. It gives facts, and no text for a page.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta

from django.contrib.auth.models import AbstractUser
from django.db.models import Count, Q, QuerySet

from reststroke.calls.decisions import closed_by_person
from reststroke.models import (
    Call,
    Decision,
    Rule,
    RuleRemoval,
    RuleVersion,
    Tool,
)
from reststroke.rights import calls_open_to, can_decide, can_write_rules
from reststroke.rules.evaluation import (
    ALL_OBSERVATION_CODES,
    OBSERVATION_CODES,
    OBSERVED_ACCEPT,
    OBSERVED_ACCEPT_WAITS,
    OBSERVED_FAILED,
    OBSERVED_REFUSE,
)
from reststroke.utils.days import midnight_of

# What a person does when they decide the opposite of the rule. A rule that asks a
# person, and a rule that could not compare its argument, have no opposite.
_OPPOSITE = {
    OBSERVED_ACCEPT: Decision.Outcome.REFUSED,
    OBSERVED_ACCEPT_WAITS: Decision.Outcome.REFUSED,
    OBSERVED_REFUSE: Decision.Outcome.ACCEPTED,
}


# The groups that a page can read in less than a second, measured with 200,000 calls.
_MOST_GROUPS = 1_000


def _is_opposite(code: str, closed: str) -> bool:
    """Return whether a person decided the opposite of what the rule would have done.

    The one test of the opposite.

    Args:
        code: The observation code of the rule on the call.
        closed: The value of ``closed_by_person()`` for the call.
    """
    return closed == _OPPOSITE.get(code)


@dataclass(frozen=True)
class TrialCounts:
    """The numbers of one version of a rule on trial, for one reader.

    Attributes:
        total: The calls to the tool that arrived while the version was on trial,
            without those that reststroke refused at the arrival. None when the
            end of the trial is not known: the purge of the audit removed the
            next version or the record of the removal of the rule, or raw SQL
            deleted the rule.
        matched: The calls on which the rule alone gives its effect. For an
            "accept" rule, only those that would have passed with no person.
        decided: The calls of ``matched`` that a person closed.
        opposite: The calls of ``decided`` where the person did the opposite: an
            acceptance for a "refuse" rule, a refusal for an "accept" rule.
        waits: The calls that an "accept" rule matched and would still have left
            to a person.
        waits_opposite: The calls of ``waits`` that a person refused.
        failed: The calls on which the rule could not compare its argument.
    """

    total: int | None
    matched: int
    decided: int
    opposite: int
    waits: int
    waits_opposite: int
    failed: int


@dataclass(frozen=True)
class RuleTrial:
    """One version of a rule on trial, and its numbers.

    Attributes:
        version: The version: its text, and its activation in ``created_at``.
        personal: Whether the rule covers the calls of one person only. None when
            it is not known: the rule was deleted, and the purge of the audit
            removed the record of that, or raw SQL wrote none. Nothing here names
            the person.
        counts: The numbers. None when they would take too long for this reader,
            who does not write the rules.
    """

    version: RuleVersion
    personal: bool | None
    counts: TrialCounts | None


def rules_on_trial(reader: AbstractUser, tool: Tool) -> list[RuleTrial]:
    """Return the rules of the tool that are on trial now, with their numbers.

    A rule outside its dates is on trial too. Four queries for a person who writes
    the rules, whatever the number of rules and calls, and those of
    ``calls_open_to()`` for the others.

    Args:
        reader: The person who reads the page.
        tool: The tool.

    Returns:
        The rules in pk order; none for a reader who neither decides the calls to
        the tool nor writes its rules.
    """
    writes = can_write_rules(reader, tool)
    if not writes and not can_decide(reader, tool):
        return []
    rules = list(
        Rule.objects.filter(tool=tool, in_force__mode=Rule.Mode.OBSERVATION)
        .select_related("in_force")
        .order_by("pk")
    )
    if not rules:
        return []
    calls = _calls_counted(reader, tool, writes)
    if calls is None:
        return [RuleTrial(rule.in_force, _is_personal(rule), None) for rule in rules]
    windows = {rule.in_force: _window(rule.in_force, None) for rule in rules}
    cited = Q()
    for version, window in windows.items():
        cited |= _cited_with(version) & window
    found: dict[tuple[str, int], Counter] = {}
    for rule, number, code, closed, count in (
        calls.filter(cited)
        .order_by()
        .annotate(closed=closed_by_person())
        .values_list(
            "audit_entries__rule",
            "audit_entries__rule_version",
            "audit_entries__reason_code",
            "closed",
        )
        .annotate(Count("pk"))
    ):
        found.setdefault((rule, number), Counter())[code, closed] = count
    # Read after the calls that match, so a call that arrives in between cannot
    # make them more than the total.
    totals = calls.aggregate(
        **{f"of_{v.pk}": Count("pk", filter=window) for v, window in windows.items()}
    )
    return [
        RuleTrial(
            version=rule.in_force,
            personal=_is_personal(rule),
            counts=_counts(
                rule.in_force,
                totals[f"of_{rule.in_force.pk}"],
                found.get((rule.in_force.rule, rule.in_force.number), Counter()),
            ),
        )
        for rule in rules
    ]


def _is_personal(known: Rule | RuleRemoval | None) -> bool | None:
    """Return whether the rule covers one person only, None when nothing says so."""
    return None if known is None else known.person_id is not None


def _calls_counted(
    reader: AbstractUser, tool: Tool, writes: bool
) -> QuerySet[Call] | None:
    """Return the calls that the rules of the tool read and that the reader may count.

    The class of a call is blank when reststroke refused it at the arrival, before
    any rule.

    Args:
        reader: The person who reads the page.
        tool: The tool.
        writes: Whether the reader writes the rules of the tool.

    Returns:
        The calls, or None when it would take too long to know which ones the
        reader may open.
    """
    calls = (
        Call.objects.filter(tool=tool)
        if writes
        else calls_open_to(reader, tool, most_groups=_MOST_GROUPS)
    )
    return None if calls is None else calls.exclude(rights_class="")


def _window(version: RuleVersion, ended_at: datetime | None) -> Q:
    """Return the condition on a call that arrived while the version was on trial.

    Args:
        version: The version.
        ended_at: When the next version or the removal of the rule ended it, None
            when it is still in force.
    """
    window = Q(created_at__gte=version.created_at)
    if ended_at is not None:
        window &= Q(created_at__lt=ended_at)
    if version.start_date is not None:
        window &= Q(created_at__gte=midnight_of(version.start_date))
    if version.end_date is not None:
        after = version.end_date + timedelta(days=1)
        window &= Q(created_at__lt=midnight_of(after))
    return window


def _cited_with(version: RuleVersion) -> Q:
    """Return the condition on a call that has an observation entry of the version."""
    return Q(
        audit_entries__rule=version.rule,
        audit_entries__rule_version=version.number,
        audit_entries__reason_code__in=ALL_OBSERVATION_CODES,
    )


def _counts(version: RuleVersion, total: int | None, found: Counter) -> TrialCounts:
    """Return the numbers of a version.

    Args:
        version: The version.
        total: The number of calls that arrived during the trial.
        found: The number of calls for each observation code and each value of
            ``closed_by_person()``.
    """
    seen, decided, opposite = Counter(), Counter(), Counter()
    for (code, closed), count in found.items():
        seen[code] += count
        decided[code] += count if closed else 0
        opposite[code] += count if _is_opposite(code, closed) else 0
    effect = OBSERVATION_CODES[version.effect]
    return TrialCounts(
        total=total,
        matched=seen[effect],
        decided=decided[effect],
        opposite=opposite[effect],
        waits=seen[OBSERVED_ACCEPT_WAITS],
        waits_opposite=opposite[OBSERVED_ACCEPT_WAITS],
        failed=seen[OBSERVED_FAILED],
    )
