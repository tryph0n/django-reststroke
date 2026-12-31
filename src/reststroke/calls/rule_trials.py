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
no numbers, and the table holds the ones that they may open among the
``NEWEST_READ`` newest calls to the tool during the trial.
When the version that came next was purged, the end of the trial is not known and
this cut looks further, at the newest calls since the activation.

What a person who only decides gets must not depend on whether a hidden call met
the condition of the rule: not a number, a place in the table, a number of pages,
nor whether the page exists. The purge of the audit makes one exception, whether
the end of the trial is known, and with it the total, the sentence on the period
and, without numbers, the calls that the table looks at: it keeps an old version
only when a record cites it, and the end of the trial before it is known only
while that version is there.

The audit cites a rule by a text and a number with no index, so each read goes
over the calls of the tool once or twice. It gives facts, and no text for a page.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from operator import itemgetter

from django.contrib.auth.models import AbstractUser
from django.core.paginator import Page, Paginator
from django.db.models import Count, Q, QuerySet
from django.utils import timezone

from reststroke.calls.decisions import closed_by_person, decisions_with_persons
from reststroke.models import (
    AuditEntry,
    Call,
    Decision,
    Rule,
    RuleRemoval,
    RuleVersion,
    Tool,
)
from reststroke.rights import (
    CallAccess,
    call_access,
    calls_open_to,
    can_decide,
    can_write_rules,
)
from reststroke.rules.evaluation import (
    ALL_OBSERVATION_CODES,
    OBSERVATION_CODES,
    OBSERVED_ACCEPT,
    OBSERVED_ACCEPT_WAITS,
    OBSERVED_FAILED,
    OBSERVED_REFUSE,
)
from reststroke.utils.days import day_of, has_ended, midnight_of

# What a person does when they decide the opposite of the rule. A rule that asks a
# person, and a rule that could not compare its argument, have no opposite.
_OPPOSITE = {
    OBSERVED_ACCEPT: Decision.Outcome.REFUSED,
    OBSERVED_ACCEPT_WAITS: Decision.Outcome.REFUSED,
    OBSERVED_REFUSE: Decision.Outcome.ACCEPTED,
}


# The groups that a page can read in less than a second, measured with 200,000 calls.
_MOST_GROUPS = 1_000

# How many of the newest calls to the tool during the trial the table looks at when
# there are more groups than that, whether the rule matched them or not.
NEWEST_READ = 5_000


def _is_opposite(code: str, closed: str) -> bool:
    """Return whether a person decided the opposite of what the rule would have done.

    The one test of the opposite: the counts, the order and the mark read it.

    Args:
        code: The observation code of the rule on the call.
        closed: The value of ``closed_by_person()`` for the call.
    """
    return closed == _OPPOSITE.get(code)


@dataclass(frozen=True)
class TrialNumbers:
    """The two numbers of the line of a rule on trial.

    Attributes:
        total: The calls to the tool that arrived while the version was on trial,
            without those that reststroke refused at the arrival. None when the
            end of the trial is not known: the purge of the audit removed the
            next version or the record of the removal of the rule, or raw SQL
            deleted the rule.
        matched: The calls on which the rule alone gives its effect. For an
            "accept" rule, only those that would have passed with no person.
    """

    total: int | None
    matched: int


@dataclass(frozen=True)
class TrialCounts(TrialNumbers):
    """The numbers of one version of a rule on trial, for one reader.

    Attributes:
        total: As ``TrialNumbers.total``.
        matched: As ``TrialNumbers.matched``.
        decided: The calls of ``matched`` that a person closed.
        opposite: The calls of ``decided`` where the person did the opposite: an
            acceptance for a "refuse" rule, a refusal for an "accept" rule.
        waits: The calls that an "accept" rule matched and would still have left
            to a person.
        waits_opposite: The calls of ``waits`` that a person refused.
        failed: The calls on which the rule could not compare its argument.
    """

    decided: int
    opposite: int
    waits: int
    waits_opposite: int
    failed: int


@dataclass(frozen=True)
class RuleTrial:
    """One rule on trial now, with the numbers of its line.

    Attributes:
        version: The version: its text, and its activation in ``created_at``.
        personal: Whether the rule covers the calls of one person only. None when
            it is not known: the rule was deleted, and the purge of the audit
            removed the record of that, or raw SQL wrote none. Nothing here names
            the person.
        numbers: The total and the calls that the rule matched. None when they
            would take too long for this reader, who does not write the rules.
    """

    version: RuleVersion
    personal: bool | None
    numbers: TrialNumbers | None


@dataclass(frozen=True)
class TrialCall:
    """One call that the rule matched or could not compare.

    Attributes:
        call: The call, with its agent, its requester, its tool, its decisions
            and its audit entries loaded.
        code: What the rule alone would have done, one of
            ``ALL_OBSERVATION_CODES``.
        opposite: Whether a person decided the opposite.
        access: The right of the reader to the call (``call_access()``), None when
            the reader may not open it.
    """

    call: Call
    code: str
    opposite: bool
    access: CallAccess | None

    @property
    def may_open(self) -> bool:
        """Whether the reader may open the call."""
        return self.access is not None


@dataclass(frozen=True)
class TrialPage:
    """One version of a rule on trial, with its numbers and a page of its calls.

    Attributes:
        version: The version: its text, and its activation in ``created_at``.
        personal: As ``RuleTrial.personal``.
        counts: The numbers. None when they would take too long for this reader,
            who does not write the rules.
        started_at: When the trial began: the later of the activation and the
            start date of the rule.
        ended: Whether the trial is over: the version was replaced, its rule
            deleted, or its end date passed.
        ended_at: The earlier of the end that the audit knows (the next version or
            the removal) and ``end_limit()``, None when neither is known: the
            purge of the audit removed the end, or the rule has no end date and
            still runs.
        tool: The tool of the rule.
        only_open_calls: Whether the numbers and the table hold only the calls
            that the reader may open. When ``counts`` is None too, the table
            holds only those among the ``NEWEST_READ`` newest calls to the tool
            during the trial.
        page: The page of ``TrialCall``: first those where a person decided the
            opposite, then the others, each newest first.
    """

    version: RuleVersion
    personal: bool | None
    counts: TrialCounts | None
    started_at: datetime
    ended: bool
    ended_at: datetime | None
    tool: Tool
    only_open_calls: bool
    page: Page


# The pk of a call that the rule matched, its observation code, and the value of
# ``closed_by_person()``. A plain tuple, because a page can read 200,000 of them.
_Match = tuple[int, str, str]
_code_and_closed = itemgetter(1, 2)


def rules_on_trial(reader: AbstractUser, tool: Tool) -> list[RuleTrial]:
    """Return the rules of the tool that are on trial now, with their numbers.

    A rule outside its dates is on trial too. Four queries for a person who writes
    the rules, whatever the number of rules and calls, and those of
    ``calls_open_to()`` for the others. It reads only what the lines of the page of
    the tool show, the total and the calls that each rule matched: the calls that a
    person closed are left to ``read_trial()``, which costs most of the time.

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
    for rule, number, code, count in (
        calls.filter(cited)
        .order_by()
        .values_list(
            "audit_entries__rule",
            "audit_entries__rule_version",
            "audit_entries__reason_code",
        )
        .annotate(Count("pk"))
    ):
        found.setdefault((rule, number), Counter())[code] = count
    # Read after the calls that match, so a call that arrives in between cannot
    # make them more than the total.
    totals = calls.aggregate(
        **{f"of_{v.pk}": Count("pk", filter=window) for v, window in windows.items()}
    )
    return [
        RuleTrial(
            version=rule.in_force,
            personal=_is_personal(rule),
            numbers=TrialNumbers(
                total=totals[f"of_{rule.in_force.pk}"],
                matched=found.get(
                    (rule.in_force.rule, rule.in_force.number), Counter()
                )[OBSERVATION_CODES[rule.in_force.effect]],
            ),
        )
        for rule in rules
    ]


def read_trial(
    reader: AbstractUser, version_pk: int, *, page: object, per_page: int
) -> TrialPage | None:
    """Return one version of a rule on trial, with its numbers and a page of its calls.

    The version may be replaced, and its rule deleted. The number of queries does
    not grow with the calls. The calls that the rule matched are read once, whole,
    as small tuples: the numbers and the order come from the same rows.

    Args:
        reader: The person who reads the page.
        version_pk: The pk of the ``RuleVersion``.
        page: The number of the page as the request gives it; a wrong value gives
            the nearest page.
        per_page: The number of calls on a page.

    Returns:
        None, with nothing that tells which, when no version on trial has this
        pk, when its tool was removed or is not known, when the reader neither
        decides the calls to the tool nor writes its rules, and when a new
        version or the removal of the rule ended the trial and it has no call
        that a reader who only decides may open.
    """
    version = RuleVersion.objects.filter(
        pk=version_pk, mode=Rule.Mode.OBSERVATION
    ).first()
    if version is None:
        return None
    rule = Rule.objects.filter(pk=version.rule).select_related("tool").first()
    removal = None
    if rule is None:
        removal = RuleRemoval.objects.filter(rule=version.rule).first()
    tool = _tool_of(version, rule, removal)
    writes = tool is not None and can_write_rules(reader, tool)
    if not writes and not can_decide(reader, tool):
        return None
    ended_at, end_known = _end_of(version, rule, removal)
    window = _window(version, ended_at)
    counted = _calls_counted(reader, tool, writes)
    if counted is None:
        calls = _open_among_the_newest(reader, tool, window)
    else:
        calls = counted.filter(window)
    matches = list(
        calls.filter(_cited_with(version))
        .order_by("-created_at", "-pk")
        .annotate(closed=closed_by_person())
        .values_list("pk", "audit_entries__reason_code", "closed")
    )
    runs = rule is not None and rule.in_force_id == version.pk
    if not writes and not matches and not runs:
        # The purge keeps an old version only when a record cites it, and a removed
        # rule can have its tool from a call only: a page with no call would tell
        # that the rule matched a hidden one.
        return None
    found = Counter(map(_code_and_closed, matches))
    counts = None
    if counted is not None:
        counts = _counts(version, calls.count() if end_known else None, found)
    return TrialPage(
        version=version,
        personal=_is_personal(rule or removal),
        counts=counts,
        started_at=_started_at(version),
        ended=not runs or has_ended(version.end_date, day_of(timezone.now())),
        ended_at=_ended_at(version, ended_at) if end_known else None,
        tool=tool,
        only_open_calls=not writes,
        page=_page_of(reader, _opposite_first(matches, found), page, per_page),
    )


def _ended_at(version: RuleVersion, ended_at: datetime | None) -> datetime | None:
    """Return the earlier of the end that the audit knows and the end date."""
    moments = [moment for moment in (ended_at, end_limit(version)) if moment]
    return min(moments, default=None)


def _started_at(version: RuleVersion) -> datetime:
    """Return when the version began its trial: the activation or the start date."""
    if version.start_date is None:
        return version.created_at
    return max(version.created_at, midnight_of(version.start_date))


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


def _open_among_the_newest(
    reader: AbstractUser, tool: Tool, window: Q
) -> QuerySet[Call]:
    """Return the calls that the reader may open among the newest of a trial.

    The cut counts the calls that the rule did not match too. With a cut on the
    calls that it matched, a hidden call would push an old one out of the table
    only when it meets the condition of the rule, and so tell one of its arguments.

    Args:
        reader: The person who reads the page.
        tool: The tool.
        window: The condition of ``_window()``.
    """
    newest = (
        Call.objects.filter(window, tool=tool)
        .exclude(rights_class="")
        .select_related("tool")
        .defer("requester_message", "justification", "evidence")
        .order_by("-created_at", "-pk")[:NEWEST_READ]
    )
    access = call_access(reader, newest)
    return Call.objects.filter(pk__in=[pk for pk, right in access.items() if right])


def _end_of(
    version: RuleVersion, rule: Rule | None, removal: RuleRemoval | None
) -> tuple[datetime | None, bool]:
    """Return when the trial of the version ended, and whether this is known.

    The purge of the audit can remove the version that came next, or the record of
    the removal. The time is then the one of the first later change that is left,
    or None: the trial ended before it. A trial that still runs has None too, and
    this is known.
    """
    following = (
        RuleVersion.objects.filter(rule=version.rule, number__gt=version.number)
        .order_by("number")
        .first()
    )
    if following is not None:
        return following.created_at, following.number == version.number + 1
    if removal is not None:
        return removal.created_at, removal.rule_version == version.number
    return None, rule is not None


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
    limit = end_limit(version)
    if limit is not None:
        window &= Q(created_at__lt=limit)
    return window


def end_limit(version: RuleVersion) -> datetime | None:
    """Return the first moment after the end date of the version, None with no end date.

    The end date is the last day of the trial, so a call counts before this moment.
    """
    if version.end_date is None:
        return None
    return midnight_of(version.end_date + timedelta(days=1))


def _cited_with(version: RuleVersion) -> Q:
    """Return the condition on a call that has an observation entry of the version."""
    return Q(
        audit_entries__rule=version.rule,
        audit_entries__rule_version=version.number,
        audit_entries__reason_code__in=ALL_OBSERVATION_CODES,
    )


def _tool_of(
    version: RuleVersion, rule: Rule | None, removal: RuleRemoval | None
) -> Tool | None:
    """Return the tool of the version, None when it was removed or is not known.

    No version stores its tool. The calls of the trial have a link to it, which
    holds after a change of its names. With no such call, the record of the removal
    gives the names; a tool created again under them later is another tool.
    """
    if rule is not None:
        return rule.tool
    entry = (
        AuditEntry.objects.filter(
            rule=version.rule,
            rule_version=version.number,
            reason_code__in=ALL_OBSERVATION_CODES,
        )
        .select_related("call__tool")
        .first()
    )
    if entry is not None:
        return entry.call.tool
    if removal is None:
        return None
    return Tool.objects.filter(
        server=removal.server_name,
        name=removal.tool_name,
        created_at__lte=version.created_at,
    ).first()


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


def _opposite_first(matches: Sequence[_Match], found: Counter) -> list[_Match]:
    """Return the matches where a person decided the opposite, then the others.

    Each part keeps the order of ``matches``. ``found`` holds the few pairs of a
    code and an outcome that ``matches`` has, so each pair is tested once.
    """
    opposite = {pair for pair in found if _is_opposite(*pair)}
    first = [match for match in matches if _code_and_closed(match) in opposite]
    rest = [match for match in matches if _code_and_closed(match) not in opposite]
    return first + rest


def _page_of(
    reader: AbstractUser, matches: Sequence[_Match], number: object, per_page: int
) -> Page:
    """Return the page of ``TrialCall``, with the calls of that page only loaded."""
    page = Paginator(matches, per_page).get_page(number)
    calls = (
        Call.objects.select_related("agent", "requester", "tool")
        .prefetch_related(decisions_with_persons(), "audit_entries")
        .in_bulk([pk for pk, _, _ in page.object_list])
    )
    access = call_access(reader, calls.values())
    page.object_list = [
        TrialCall(
            call=calls[pk],
            code=code,
            opposite=_is_opposite(code, closed),
            access=access[pk],
        )
        for pk, code, closed in page.object_list
        # The purge can remove a call between the two reads.
        if pk in calls
    ]
    return page
