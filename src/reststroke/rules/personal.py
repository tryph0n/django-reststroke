"""The personal rule: an "accept" rule that covers one person's calls to a tool (#493)."""

from django.contrib.auth.models import AbstractUser
from django.db import transaction
from django.db.models import Q

from reststroke.models import Rule, RuleText, Tool, WaitingRuleText


def make_personal_rule(person: AbstractUser, tool: Tool) -> Rule:
    """Return the personal rule of ``person`` for ``tool``, made if it does not exist.

    The rule has a waiting text with the effect "accept", no argument and no
    budget, written by ``person``, and it covers the calls of ``person`` only.
    It decides nothing until a second person activates it, as any "accept"
    rule (#133). A rule of ``person`` on ``tool`` with that text, waiting or in
    force, is returned as it is: a second call makes no second rule. The tool
    row is locked, so two calls at the same moment make one rule. The function
    writes inside the transaction of its caller.

    Args:
        person: The requester that the rule covers, and the author of its text.
        tool: The tool of the rule.

    Returns:
        The rule, new or existing.

    Raises:
        ValidationError: The tool is marked "sends data out", which no
            "accept" rule may cover (``WaitingRuleText.clean()``).
    """
    with transaction.atomic():
        locked = Tool.objects.select_for_update().get(pk=tool.pk)
        text = {"effect": RuleText.Effect.ACCEPT, "argument": "", "daily_budget": None}
        waiting = {f"waiting__{name}": value for name, value in text.items()}
        in_force = {f"in_force__{name}": value for name, value in text.items()}
        existing = Rule.objects.filter(
            Q(**waiting) | Q(**in_force), person=person, tool=locked
        ).first()
        if existing is not None:
            return existing
        rule = Rule(tool=locked, person=person)
        waiting = WaitingRuleText(rule=rule, author=person, **text)
        waiting.clean()
        rule.save()
        waiting.rule = rule
        waiting.save()
        return rule
