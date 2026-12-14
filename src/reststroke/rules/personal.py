"""The personal rule: an "accept" rule that covers one person's calls to a tool (#493)."""

from django.contrib.auth.models import AbstractUser
from django.db import transaction
from django.db.models import Q

from reststroke.models import Call, Rule, RuleText, Tool, WaitingRuleText
from reststroke.rights import decision_refusal


def offers_personal_rule(person: AbstractUser, call: Call) -> bool:
    """Return whether the person may make a personal rule when they accept the call.

    The person must be the requester of the call, the call must be within their
    rights and the tool must not reserve own calls to a right that they lack
    (``decision_refusal()`` gives None), and the tool must not be marked "sends
    data out", which no "accept" rule may cover. The database is read at each
    call: no cache.

    Args:
        person: The person who decides.
        call: The call that they decide.
    """
    tool = call.tool
    return (
        tool is not None
        and call.requester_id == person.pk
        and decision_refusal(person, call) is None
        and not tool.sends_data_out
    )


def make_personal_rule(person: AbstractUser, tool: Tool) -> Rule:
    """Return the personal rule of ``person`` for ``tool``, made if it does not exist.

    The rule has a waiting text with the effect "accept", no argument and no
    budget, written by ``person``, and it covers the calls of ``person`` only.
    It decides nothing until a second person activates it, as any "accept"
    rule (#133). A rule of ``person`` on ``tool`` with that text, waiting or in
    force, is returned as it is: a second call makes no second rule. The tool
    row is locked (``FOR NO KEY UPDATE``: it serializes the two calls and
    does not block the key share that the insert of a call takes), so two calls at the same moment make one rule. The function
    writes inside the transaction of its caller; ``decide()`` calls it after it
    locked the call, so the tool is locked after the call (ADR-004, "The tool
    report").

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
        locked = Tool.objects.select_for_update(no_key=True).get(pk=tool.pk)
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
