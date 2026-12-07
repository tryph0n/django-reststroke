"""Helpers for the tests of rules: make, activate, check and read the text of a rule.

The text of a rule is its seven fields: ``effect``, ``argument``, ``value``,
``daily_budget``, ``start_date``, ``end_date`` and ``mode``. Every helper
names them without a prefix, so a change in the way that a rule stores its
text changes this module, not the tests.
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
)


def rule_text(
    effect,
    argument="",
    value="",
    daily_budget=None,
    start_date=None,
    end_date=None,
    mode=Rule.Mode.ACTIVE,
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
    }


def rule_in_force(
    tool, effect=Rule.Effect.ACCEPT, argument="", value="", pk=None, **text
):
    """Create a rule with a text in force, as an activation leaves it.

    The rule has version 1 and the ``RuleVersion`` row number 1 holds its text.
    """
    fields = rule_text(effect, argument, value, **text)
    rule = Rule.objects.create(
        pk=pk,
        tool=tool,
        version=1,
        **fields,
        **{f"proposed_{name}": value for name, value in fields.items()},
    )
    rule.in_force = RuleVersion.objects.create(rule=str(rule.pk), number=1, **fields)
    rule.save(update_fields=["in_force"])
    return rule


def waiting_rule(tool, author=None, effect=Rule.Effect.ACCEPT, **text):
    """Create a rule with no text in force and a waiting text, written by ``author``."""
    fields = rule_text(effect, **text)
    return Rule.objects.create(
        tool=tool,
        proposed_by=author,
        **{f"proposed_{name}": value for name, value in fields.items()},
    )


def unsaved_rule(effect=Rule.Effect.ACCEPT, pk=None, **text):
    """Return a rule with a text in force, not saved, for ``evaluate_rules()``."""
    fields = rule_text(effect, **text)
    return Rule(pk=pk, in_force=RuleVersion(rule=str(pk), number=1, **fields))


def propose(rule, author, **text):
    """Write the fields of ``text`` in the waiting text of ``rule``, for ``author``."""
    rule.refresh_from_db()
    for name, value in text.items():
        setattr(rule, f"proposed_{name}", value)
    rule.proposed_by = author
    rule.save()


def rule_form(
    tool=None,
    effect="accept",
    argument="",
    value="",
    daily_budget="",
    start_date="",
    end_date="",
    mode="active",
):
    """Return the data that the admin form of a rule takes, for an add or a change.

    A change takes no ``tool``: the form shows the tool and does not edit it.
    """
    text = rule_text(effect, argument, value, daily_budget, start_date, end_date, mode)
    data = {f"proposed_{name}": value for name, value in text.items()}
    if tool is not None:
        data["tool"] = tool.pk
    return data


MISSING = object()


def activate(rule, user, **seen):
    """Activate the waiting text of ``rule`` as ``user``, and return the record.

    The person saw the waiting text as stored. ``seen`` gives the fields of the
    text that the activation page showed, when they differ from it; a field
    whose value is ``MISSING`` is left out of the mapping that the activation gets.
    """
    text = {**waiting_text(rule), **seen}
    return activate_rule(
        rule, user, {name: v for name, v in text.items() if v is not MISSING}
    )


def propose_and_activate(rule, people, effect, **text):
    """Write a text as ``people[0]`` and activate it as ``people[1]``."""
    propose(rule, people[0], effect=effect, **text)
    return activate(rule, people[1])


def check_waiting_text(tool, effect, **text):
    """Run the validation of a waiting text on ``tool``; raise ``ValidationError``."""
    WaitingRuleText(rule=Rule(tool=tool), **rule_text(effect, **text)).full_clean(
        exclude=["rule", "author"]
    )


def text_in_force(rule):
    """Return the text in force of ``rule``, as stored."""
    stored = Rule.objects.get(pk=rule.pk)
    return {name: getattr(stored, name) for name in TEXT_FIELDS}


def waiting_text(rule):
    """Return the waiting text of ``rule``, as stored."""
    stored = Rule.objects.get(pk=rule.pk)
    return {name: getattr(stored, f"proposed_{name}") for name in TEXT_FIELDS}


def get_rule_in_force(effect, **where):
    """Return the one rule whose text in force has ``effect``, among ``where``."""
    return Rule.objects.get(effect=effect, **where)


def get_rule_never_activated(**where):
    """Return the one rule with a waiting text and no text in force, among ``where``."""
    return Rule.objects.get(effect="", proposed_by__isnull=False, **where)
