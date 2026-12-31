"""The personal rule: an "accept" rule that covers one person's calls to a tool."""

from collections.abc import Sequence

from django.contrib.auth.models import AbstractUser
from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone

from reststroke.models import Call, Rule, RuleText, Tool, WaitingRuleText
from reststroke.right_entries import acting_as
from reststroke.rights import can_write_rules, decision_refusal
from reststroke.rules.evaluation import accept_is_overridden
from reststroke.rules.in_force import requirements_now, rules_in_force
from reststroke.rules.new_rule import save_new_rule
from reststroke.utils.days import day_of


def offers_personal_rule(
    person: AbstractUser, call: Call, rules: Sequence[Rule] | None = None
) -> bool:
    """Return whether the person may make a personal rule when they accept the call.

    The person must be the requester of the call, the call must be within their
    rights and the tool must not reserve own calls to a right that they lack
    (``decision_refusal()`` gives None), and the tool must not be marked "may send
    data out", which no "accept" rule may cover. The call must need one approval
    (``requirements_now()``): a rule is not a person, so an "accept" rule passes
    no call for which the tool or an "ask" rule asks for several. No rule that
    wins over "accept" decides the call today (``accept_is_overridden()``: a
    "refuse" rule, a rule that fails, an "ask" rule that matches), because the
    personal rule would not pass the next calls like it. The daily budget, the
    review of the tool and the right of the agent do not count: they clear.
    The database is read at each call: no cache.

    Args:
        person: The person who decides.
        call: The call that they decide.
        rules: The rules in force of its tool, when the caller already loaded
            them (``rules_in_force()``); ``None`` reads them now.
    """
    tool = call.tool
    if tool is None or call.requester_id != person.pk or tool.sends_data_out:
        return False
    if rules is None:
        rules = rules_in_force([tool.pk])[tool.pk]
    return (
        decision_refusal(person, call, rules) is None
        and requirements_now(call, rules).approvals == 1
        and not accept_is_overridden(
            rules, call.arguments or {}, day_of(timezone.now())
        )
    )


# What the box "Do not ask me again" writes.
_TEXT = {"effect": RuleText.Effect.ACCEPT, "argument": "", "daily_budget": None}


def personal_rule_on(person: AbstractUser, tool: Tool) -> Rule | None:
    """Return the rule that the box "Do not ask me again" made, or None.

    It is the rule of ``person`` on ``tool`` with the text of the box, waiting or in
    force.
    """
    waiting = {f"waiting__{name}": value for name, value in _TEXT.items()}
    in_force = {f"in_force__{name}": value for name, value in _TEXT.items()}
    return Rule.objects.filter(
        Q(**waiting) | Q(**in_force), person=person, tool=tool
    ).first()


def make_personal_rule(person: AbstractUser, tool: Tool) -> Rule:
    """Return the personal rule of ``person`` for ``tool``, made if it does not exist.

    The rule has a waiting text with the effect "accept", no argument and no
    budget, written by ``person``, and it covers the calls of ``person`` only.
    It decides nothing until a second person activates it, as any "accept"
    rule. A rule of ``person`` on ``tool`` with that text, waiting or in
    force, is returned as it is: a second call makes no second rule. The tool
    row is locked (``FOR NO KEY UPDATE``: it serializes the two calls and
    does not block the key share that the insert of a call takes), so two calls
    at the same moment make one rule. The function writes inside the
    transaction of its caller; ``decide()`` calls it after it locked the call,
    so the tool is locked after the call (ADR-004, "The tool report").

    Args:
        person: The requester that the rule covers, and the author of its text.
        tool: The tool of the rule.

    Returns:
        The rule, new or existing.

    Raises:
        ValidationError: The tool is marked "may send data out", which no
            "accept" rule may cover (``WaitingRuleText.clean()``).
    """
    with transaction.atomic():
        locked = Tool.objects.select_for_update(no_key=True).get(pk=tool.pk)
        existing = personal_rule_on(person, locked)
        if existing is not None:
            return existing
        rule = Rule(tool=locked, person=person)
        waiting = WaitingRuleText(rule=rule, author=person, **_TEXT)
        save_new_rule(rule, waiting)
        return rule


def may_remove_personal_rule(person: AbstractUser, rule: Rule) -> bool:
    """Return whether ``person`` may remove ``rule``, a personal rule.

    Its own person may, a person with the right to write the rules of its tool
    may (the managers of a tool keep control of its rules), and a superuser may.
    Nobody else. A rule with no person is no personal rule: the answer is no.
    As for any rule, only a superuser removes a rule in force whose
    effect is "refuse" or "ask": a person who may write its text can have made
    it so. The database is read at each call: no cache.

    Args:
        person: The person who asks to remove the rule.
        rule: The rule, as stored.
    """
    if rule.person_id is None or not person.is_active:
        return False
    in_force = rule.in_force
    if (
        in_force is not None
        and in_force.effect in (Rule.Effect.REFUSE, Rule.Effect.ASK)
        and not person.is_superuser
    ):
        return False
    return rule.person_id == person.pk or can_write_rules(person, rule.tool)


def personal_rules_of(person: AbstractUser) -> QuerySet[Rule]:
    """Return the personal rules of ``person``, oldest first, with what a page shows."""
    return Rule.objects.filter(person=person).select_related(
        "tool", "in_force", "waiting"
    )


def remove_personal_rule(rule_id: int, person: AbstractUser) -> bool:
    """Remove the personal rule ``rule_id`` if ``person`` may, and return whether it did.

    The rule row is locked (``FOR UPDATE``, that row only), then the right is
    checked on the rule as stored, so an activation that committed meanwhile
    counts, as in ``RuleAdmin.delete_model()``. The delete then removes the
    waiting row and the rule. It locks no call and no tool, so it keeps the order
    of ADR-004 (call, then tool) whatever the caller holds. The versions and the
    activation records stay: they cite the rule by its pk as text, so an audit
    entry that cites it still reads. The later calls of the person to the tool
    go by the other rules of the tool (a rule for every requester still
    decides them), and wait for a person when no rule decides them.

    Args:
        rule_id: The pk of the rule.
        person: The person who removes it.
    """
    with transaction.atomic():
        rule = (
            Rule.objects.select_for_update(of=("self",))
            .select_related("in_force")
            .filter(pk=rule_id)
            .first()
        )
        if rule is None or not may_remove_personal_rule(person, rule):
            return False
        with acting_as(person):
            rule.delete()
        return True
