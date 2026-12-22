"""The one place that saves a new rule with its waiting text (#133)."""

from reststroke.models import Rule, WaitingRuleText


def save_new_rule(rule: Rule, waiting: WaitingRuleText) -> None:
    """Check the waiting text, then save the new rule and the text together.

    The caller holds the transaction and the lock of its tool row, and builds
    ``waiting`` with ``rule`` as its rule, not yet saved. A text that fails
    ``WaitingRuleText.clean()`` raises ``ValidationError`` and saves nothing.

    Args:
        rule: The rule, not saved.
        waiting: Its waiting text, not saved.
    """
    waiting.clean()
    rule.save()
    waiting.rule = rule
    waiting.save()
