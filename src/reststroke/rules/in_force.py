"""The rules in force of the tools, and what they ask now of a stored call."""

from collections.abc import Collection, Sequence
from datetime import date

from django.db.models import Q
from django.utils import timezone

from reststroke.models import Call, Rule, Tool
from reststroke.rules.evaluation import (
    Requirements,
    RuleSource,
    call_requirements,
    rule_decides,
)
from reststroke.utils.days import day_of, has_ended


def rules_in_force(
    tool_ids: Collection[int | None], person_ids: Collection[int] = ()
) -> dict[int | None, list[Rule]]:
    """Return the rules of each tool that have a text in force, in one query.

    The only query of the rules that judge a call: an arrival reads one tool
    with it, and the list of the calls to decide reads the tools of all its
    calls. It holds the rules in observation and the rules outside their dates,
    which their readers leave out. It takes no lock, so a rule that comes into
    force after the read is not in it.

    Args:
        tool_ids: The pks of the tools; ``None`` stands for a removed tool.
        person_ids: The pks of the requesters whose personal rules are read
            with the rules that cover every requester. None by default: a
            personal rule only accepts, so it asks nothing of a person who
            decides (``call_requirements()``).

    Returns:
        For each of ``tool_ids``, its rules in pk order, each with its version
        in force loaded; an empty list for a tool with none, and for ``None``.
    """
    by_tool: dict[int | None, list[Rule]] = {tool_id: [] for tool_id in tool_ids}
    rules = (
        Rule.objects.filter(
            Q(person__isnull=True) | Q(person__in=person_ids),
            tool__in=list(by_tool),
            in_force__isnull=False,
        )
        .select_related("in_force")
        .order_by("pk")
    )
    for rule in rules:
        by_tool[rule.tool_id].append(rule)
    return by_tool


def accept_rule_in_force(tool: Tool) -> bool:
    """Return whether an "accept" rule is in force on the tool today, or will start.

    The rule counts when its text in force has the effect "accept", is active
    and has not ended. A rule that starts later counts, because it then accepts
    calls with no other action; a rule in observation does not, because it
    accepts no call. A personal rule counts too, so this reads the rules of
    every person, not ``rules_in_force()``. It reads the database now and takes
    no lock.

    Args:
        tool: The tool.

    Returns:
        True when removing the mark "may send data out" would let such a rule
        accept calls that wait for a person.
    """
    # The same test as ``has_ended()`` in ``utils/days.py``: the rule holds through its end date.
    today = day_of(timezone.now())
    return (
        Rule.objects.filter(
            tool=tool,
            in_force__effect=Rule.Effect.ACCEPT,
            in_force__mode=Rule.Mode.ACTIVE,
        )
        .filter(Q(in_force__end_date__isnull=True) | Q(in_force__end_date__gte=today))
        .exists()
    )


def requirements_now(call: Call, rules: Sequence[Rule] | None = None) -> Requirements:
    """Return what a stored call needs now from the persons who decide it.

    The level and the number of approvals are each the larger of the one that
    the call got at its arrival and the one that ``call_requirements()`` gives
    today, for its stored arguments and the number of its tool now. So a
    stricter rule or tool covers the calls that already wait, from its commit,
    and a weaker or deleted rule, or a lower number of the tool, never takes a
    call below what it got at its arrival. A call whose tool was removed has no
    rule to read, and keeps its stored level and number. The decision, the
    forward and the pages all read this function.

    Args:
        call: The call, as stored. It reads ``tool``: a list of calls loads it
            with ``select_related("tool")``.
        rules: The rules in force of the tool of the call, when the caller
            already loaded them (``rules_in_force()``); ``None`` reads them now.

    Returns:
        The level and the number, each with its source. The stored source holds
        unless a rule in force, or the tool for the number, gives more now.
    """
    if rules is None:
        rules = rules_in_force([call.tool_id])[call.tool_id]
    found = call_requirements(
        rules,
        call.arguments or {},
        day_of(timezone.now()),
        tool_approvals=1 if call.tool is None else call.tool.approvals_needed,
    )
    if found.level <= call.level:
        found = found._replace(
            level=call.level,
            level_source=stored_source(call.level_rule, call.level_rule_version),
        )
    if found.approvals <= call.approvals_needed:
        found = found._replace(
            approvals=call.approvals_needed,
            approvals_source=stored_source(
                call.approvals_rule, call.approvals_rule_version
            ),
        )
    return found


def stored_source(rule: str, version: int | None) -> RuleSource | None:
    """Return the source that a call stores, or None when it stores no rule."""
    return RuleSource(rule, version) if rule else None


def levels_given(rules: Sequence[Rule], today: date) -> list[int]:
    """Return the sensitivity levels that the rules in force give, lowest first.

    A rule gives a level when its text in force is "ask", active, with a level
    above 0 (``RuleText.asks_with_a_level()``) and it decides on ``today``
    (``rule_decides()``, as ``call_requirements()`` reads it): a rule in
    observation, an ended rule and a rule not yet started give none, and a text
    that waits is not in force.

    Args:
        rules: The rules in force of one tool (``rules_in_force()``).
        today: The day, as ``requirements_now()`` takes it.

    Returns:
        Each level once.
    """
    return sorted(
        {
            rule.in_force.level
            for rule in rules
            if rule.in_force.asks_with_a_level() and rule_decides(rule, today)
        }
    )


def arguments_of_levels(rules: Sequence[Rule], today: date, *, above: int) -> list[str]:
    """Return the names of the arguments that can put a call above a level.

    For two calls to one tool with the same stored level and the same values of
    these arguments, ``requirements_now()`` gives a level above ``above`` to both
    or to none. A rule that starts later counts too, so the answer still holds
    when the day changes before the level is read.

    Args:
        rules: The rules in force of one tool (``rules_in_force()``).
        today: The day in the default time zone.
        above: The level. A rule that gives this level or less names nothing.

    Returns:
        Each name once, in order. A rule on every call reads no argument.
    """
    return sorted(
        {
            rule.in_force.argument
            for rule in rules
            if rule.in_force.asks_with_a_level()
            and rule.in_force.level > above
            and rule.in_force.mode == Rule.Mode.ACTIVE
            and not has_ended(rule.in_force.end_date, today)
        }
        - {""}
    )
