"""The rules in force of the tools, and what they ask now of a stored call."""

from collections.abc import Collection, Sequence
from datetime import date

from django.db.models import Q
from django.utils import timezone

from reststroke.models import Call, Rule
from reststroke.rules.evaluation import Requirements, call_requirements, rule_decides
from reststroke.utils.days import day_of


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


def requirements_now(call: Call, rules: Sequence[Rule] | None = None) -> Requirements:
    """Return what a stored call needs now from the person who decides it (#671).

    The level is the larger of the level that the call got at its arrival and
    the one that ``call_requirements()`` gives today for its stored arguments.
    So a stricter rule covers the calls that already wait, from the commit of
    its activation, and a weaker or deleted rule never takes a call below the
    level of its arrival. A call whose tool was removed has no rule to read, and
    keeps its stored level.

    Args:
        call: The call, as stored.
        rules: The rules in force of the tool of the call, when the caller
            already loaded them (``rules_in_force()``); ``None`` reads them now.

    Returns:
        The level, and the rule in force that raised it above the stored one;
        no rule when the stored level holds (``Call.level_rule`` is its source).
    """
    if rules is None:
        rules = rules_in_force([call.tool_id])[call.tool_id]
    found = call_requirements(rules, call.arguments or {}, day_of(timezone.now()))
    return found if found.level > call.level else Requirements(call.level, None)


def levels_given(rules: Sequence[Rule], today: date) -> list[int]:
    """Return the sensitivity levels that the rules in force give, lowest first (#673).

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
