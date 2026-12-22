"""Helpers for the demo tests that read, make and activate rules.

A copy of what the demo tests use of ``tests/rules.py``: they do not import a
file of ``tests/``, because they leave this repository with the demo.
"""

from reststroke.models import Rule, RuleVersion, WaitingRuleText
from reststroke.rules.activations import activate_rule

TEXT_FIELDS = (
    "effect",
    "argument",
    "value",
    "daily_budget",
    "start_date",
    "end_date",
    "mode",
    "comparison",
    "negated",
    "texts",
    "kind",
    "lower_bound",
    "upper_bound",
    "level",
    "approvals_needed",
)


def rule_text(
    effect,
    argument="",
    value="",
    daily_budget=None,
    start_date=None,
    end_date=None,
    mode=Rule.Mode.ACTIVE,
    comparison=Rule.Comparison.EXACT,
    negated=False,
    texts="",
    kind=None,
    lower_bound=None,
    upper_bound=None,
    level=0,
    approvals_needed=1,
):
    """Return a text of a rule, with the defaults of a rule that matches every call."""
    return {
        "effect": effect,
        "argument": argument,
        "value": value,
        "daily_budget": daily_budget,
        "start_date": start_date,
        "end_date": end_date,
        "mode": mode,
        "comparison": comparison,
        "negated": negated,
        "texts": texts,
        "kind": kind,
        "lower_bound": lower_bound,
        "upper_bound": upper_bound,
        "level": level,
        "approvals_needed": approvals_needed,
    }


def rule_in_force(
    tool, effect=Rule.Effect.ACCEPT, argument="", value="", pk=None, **text
):
    """Create a rule with a text in force, as an activation leaves it."""
    fields = rule_text(effect, argument, value, **text)
    rule = Rule.objects.create(pk=pk, tool=tool)
    rule.in_force = RuleVersion.objects.create(rule=str(rule.pk), number=1, **fields)
    rule.save(update_fields=["in_force"])
    return rule


def rule_form(
    tool=None,
    effect="accept",
    argument="",
    value="",
    daily_budget="",
    start_date="",
    end_date="",
    mode="active",
    comparison="exact",
    negated=False,
    texts="",
    kind="",
    lower_bound="",
    upper_bound="",
    level=0,
    approvals_needed=1,
):
    """Return the data that the admin form of a rule takes, for an add or a change."""
    text = rule_text(
        effect,
        argument,
        value,
        daily_budget,
        start_date,
        end_date,
        mode,
        comparison,
        negated,
        texts,
        kind,
        lower_bound,
        upper_bound,
        level,
        approvals_needed,
    )
    data = {f"waiting_{name}": value for name, value in text.items()}
    if tool is not None:
        data["tool"] = tool.pk
    return data


def text_in_force(rule):
    """Return the text in force of ``rule``, as stored."""
    stored = Rule.objects.select_related("in_force").get(pk=rule.pk).in_force
    if stored is None:
        return rule_text("")
    return {name: getattr(stored, name) for name in TEXT_FIELDS}


def waiting_text(rule):
    """Return the waiting text of ``rule``, as stored."""
    stored = WaitingRuleText.objects.get(rule=rule)
    return {name: getattr(stored, name) for name in TEXT_FIELDS}


def waiting_author(rule):
    """Return the author of the waiting text of ``rule``, or None if none waits."""
    row = WaitingRuleText.objects.filter(rule=rule).select_related("author").first()
    return row.author if row else None


def activate(rule, user, **seen):
    """Activate the waiting text of ``rule`` as ``user``, and return the record.

    The person saw the waiting text as stored, or the text in force when none
    waits. ``seen`` gives the fields of the text that the activation page
    showed, when they differ from it.
    """
    shown = waiting_text if waiting_author(rule) else text_in_force
    return activate_rule(rule, user, {**shown(rule), **seen})


def get_rule_in_force(effect, **where):
    """Return the one rule whose text in force has ``effect``, among ``where``."""
    return Rule.objects.get(in_force__effect=effect, **where)


def get_rule_never_activated(**where):
    """Return the one rule with a waiting text and no text in force, among ``where``."""
    return Rule.objects.get(in_force__isnull=True, waiting__isnull=False, **where)


def check_waiting_text(tool, effect, **text):
    """Run the validation of a waiting text on ``tool``; raise ``ValidationError``."""
    WaitingRuleText(rule=Rule(tool=tool), **rule_text(effect, **text)).full_clean(
        exclude=["rule", "author"]
    )
