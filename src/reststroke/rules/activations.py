"""The activation of the waiting text of a rule by a second person (#133)."""

from collections.abc import Mapping
from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import transaction
from django.db.models import Max

from reststroke.models import (
    Rule,
    RuleActivation,
    RuleText,
    RuleVersion,
    WaitingRuleText,
)
from reststroke.rights import can_write_rules
from reststroke.rules.weakening import weaker_fields

# The user has no right to write the rules on the tool of the rule.
NO_RIGHT_TO_WRITE_RULES = "no_right_to_write_rules"
# No text waits for activation on the rule.
NOTHING_WAITS = "nothing_waits"
# The user wrote the waiting text and is not a superuser.
AUTHOR_CANNOT_ACTIVATE = "author_cannot_activate"
# The waiting text is not the text that the user saw.
TEXT_CHANGED = "text_changed"
# The waiting text can lower the level or the number of approvals that the rule
# gives to its calls, and the user is not a superuser.
WEAKER_TEXT_NEEDS_SUPERUSER = "weaker_text_needs_superuser"


class ActivationRefused(Exception):
    """An activation that reststroke refuses, with the code of the reason."""

    def __init__(self, reason_code: str) -> None:
        self.reason_code = reason_code
        super().__init__(reason_code)


def activate_rule(
    rule: Rule,
    user: AbstractUser,
    seen: Mapping[str, Any],
) -> RuleActivation:
    """Make the waiting text of the rule the text in force, and return the record.

    The rule is read again under a row lock, so of two activations at the same
    time only one counts. The right is checked first, then that a text waits,
    then that the user is not its author (a superuser may be), then that the
    waiting text is the one that the user saw (CWE-367): ``seen`` is that text
    as one mapping, with a key for each field of ``RuleText`` and no other. A
    difference, a missing field or an unknown field gives ``text_changed``,
    because a field that the person did not see is never activated. The waiting
    row is locked until the commit, so an edit cannot commit between the
    compare and the delete. The change of the rule and its record are in one
    transaction. A refusal writes nothing and raises ``ActivationRefused``. The
    waiting text becomes the next version of the rule, kept in a
    ``RuleVersion``, ``Rule.in_force`` points to it, and the waiting row is
    deleted. The number is the highest number of the versions of the rule plus
    one, read under the rule lock. The record cites that version (#192).

    Last, a text that can lower the sensitivity level or the number of
    approvals that the rule gives to its calls needs a superuser
    (``weaker_fields()``, #670, #674). The text in force is read under the rule
    lock, and a rule writer who is not a superuser gets
    ``weaker_text_needs_superuser``.
    """
    with transaction.atomic():
        locked = Rule.objects.select_for_update().get(pk=rule.pk)
        if not can_write_rules(user, locked.tool):
            raise ActivationRefused(NO_RIGHT_TO_WRITE_RULES)
        waiting = (
            WaitingRuleText.objects.select_for_update().filter(rule=locked).first()
        )
        if waiting is None:
            raise ActivationRefused(NOTHING_WAITS)
        if user.pk == waiting.author_id and not user.is_superuser:
            raise ActivationRefused(AUTHOR_CANNOT_ACTIVATE)
        names = RuleText.text_field_names()
        if set(seen) != set(names) or any(
            seen[name] != getattr(waiting, name) for name in names
        ):
            raise ActivationRefused(TEXT_CHANGED)
        if weaker_fields(locked.in_force, waiting) and not user.is_superuser:
            raise ActivationRefused(WEAKER_TEXT_NEEDS_SUPERUSER)
        text = {name: getattr(waiting, name) for name in names}
        highest = RuleVersion.objects.filter(rule=str(locked.pk)).aggregate(
            highest=Max("number")
        )["highest"]
        version = RuleVersion.objects.create(
            rule=str(locked.pk),
            number=(highest or 0) + 1,
            author_id=waiting.author_id,
            **text,
        )
        locked.in_force = version
        locked.save(update_fields=["in_force"])
        waiting.delete()
        return RuleActivation.objects.create(
            rule=str(locked.pk),
            rule_version=version.number,
            actor=user,
            author_id=version.author_id,
            by_superuser_alone=user.pk == version.author_id,
        )
