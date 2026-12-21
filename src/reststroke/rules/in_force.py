"""The rules in force of the tools."""

from collections.abc import Collection

from django.db.models import Q

from reststroke.models import Rule


def rules_in_force(
    tool_ids: Collection[int | None], person_ids: Collection[int] = ()
) -> dict[int | None, list[Rule]]:
    """Return the rules of each tool that have a text in force, in one query.

    The only query of the rules that judge a call. It holds the rules in
    observation and the rules outside their dates, which their readers leave
    out. It takes no lock, so a rule that comes into force after the read is not
    in it.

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
