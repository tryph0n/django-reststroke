"""Helpers for the tests of rules: make, activate, check and read the text of a rule.

The text of a rule is its fifteen fields: ``effect``, ``argument``, ``value``,
``daily_budget``, ``start_date``, ``end_date``, ``mode``, ``comparison``,
``negated``, ``texts``, ``kind``, ``lower_bound``, ``upper_bound``, ``level`` and
``approvals_needed``. Every helper names them without a prefix, so a change in the
way that a rule stores its text changes this module, not the tests.
"""

import re

from django.contrib.auth import get_user_model
from tools import person, sign_in_filter, superuser

from reststroke.calls import arrivals
from reststroke.models import Rule, RuleVersion, WaitingRuleText
from reststroke.rules.activations import activate_rule
from reststroke.rules.evaluation import AcceptFacts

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
    """Create a rule with a text in force, as an activation leaves it.

    The ``RuleVersion`` row number 1 holds its text.
    """
    fields = rule_text(effect, argument, value, **text)
    rule = Rule.objects.create(pk=pk, tool=tool)
    rule.in_force = RuleVersion.objects.create(rule=str(rule.pk), number=1, **fields)
    rule.save(update_fields=["in_force"])
    return rule


def waiting_rule(tool, author=None, effect=Rule.Effect.ACCEPT, **text):
    """Create a rule with no text in force and a waiting text, written by ``author``.

    With no ``author``, a person made for the purpose writes it.
    """
    if author is None:
        author = (
            get_user_model().objects.filter(**sign_in_filter("waiting-author")).first()
        )
        author = author or person("waiting-author")
    rule = Rule.objects.create(tool=tool)
    WaitingRuleText.objects.create(
        rule=rule, author=author, **rule_text(effect, **text)
    )
    return rule


NO_FACTS = AcceptFacts(
    to_review=False,
    sends_data_out=False,
    approvals_needed=1,
    above_rights=False,
    agent_without_right=False,
)


def unsaved_rule(effect=Rule.Effect.ACCEPT, pk=None, **text):
    """Return a rule with a text in force, not saved, for ``evaluate_rules()``."""
    fields = rule_text(effect, **text)
    return Rule(pk=pk, in_force=RuleVersion(rule=str(pk), number=1, **fields))


def propose(rule, author, **text):
    """Write the fields of ``text`` in the waiting text of ``rule``, for ``author``."""
    rule.refresh_from_db()
    row = WaitingRuleText.objects.filter(rule=rule).first() or WaitingRuleText(
        rule=rule, **rule_text(Rule.Effect.ACCEPT)
    )
    for name, value in text.items():
        setattr(row, name, value)
    row.author = author
    row.save()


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
    """Return the data that the admin form of a rule takes, for an add or a change.

    A change takes no ``tool``: the form shows the tool and does not edit it.
    """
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


MISSING = object()


def activate(rule, user, **seen):
    """Activate the waiting text of ``rule`` as ``user``, and return the record.

    The person saw the waiting text as stored, or the text in force when none
    waits. ``seen`` gives the fields of the text that the activation page
    showed, when they differ from it; a field whose value is ``MISSING`` is
    left out of the mapping that the activation gets.
    """
    shown = waiting_text if waiting_author(rule) else text_in_force
    text = {**shown(rule), **seen}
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
    stored = Rule.objects.select_related("in_force").get(pk=rule.pk).in_force
    if stored is None:
        return rule_text("")
    return {name: getattr(stored, name) for name in TEXT_FIELDS}


def waiting_text(rule):
    """Return the waiting text of ``rule``, as stored."""
    stored = WaitingRuleText.objects.get(rule=rule)
    return {name: getattr(stored, name) for name in TEXT_FIELDS}


def hidden_fields(rule):
    """Return the POST data of the activation page of ``rule``: its waiting text."""
    text = waiting_text(rule)
    return {name: "" if value is None else value for name, value in text.items()}


def waiting_author(rule):
    """Return the author of the waiting text of ``rule``, or None if none waits."""
    row = WaitingRuleText.objects.filter(rule=rule).select_related("author").first()
    return row.author if row else None


def two_authors():
    """Create two superusers, ``author`` and ``second``, for a text that needs two."""
    return superuser("author"), superuser("second")


def activate_after_the_first_read(monkeypatch, rule, user):
    """Make ``user`` activate the waiting text of ``rule`` after the gate reads it.

    The arrival has read the rule, and not yet judged the call, when the text
    comes into force.
    """
    original = arrivals.target_refusal

    def activate_after_the_read(*args, **kwargs):
        activate(rule, user)
        return original(*args, **kwargs)

    monkeypatch.setattr(arrivals, "target_refusal", activate_after_the_read)


def hidden_inputs(page):
    """Return the name and the value of each hidden input of an HTML ``page``."""
    return dict(re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)"', page))
