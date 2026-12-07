"""The activation of the waiting text of a rule by a second person (#133)."""

from datetime import date

from django.contrib.auth.models import AbstractUser
from django.db import transaction

from reststroke.models import Rule, RuleActivation, RuleVersion
from reststroke.rights import can_write_rules

# The user has no right to write the rules on the tool of the rule.
NO_RIGHT_TO_WRITE_RULES = "no_right_to_write_rules"
# No text waits for activation on the rule.
NOTHING_WAITS = "nothing_waits"
# The user wrote the waiting text and is not a superuser.
AUTHOR_CANNOT_ACTIVATE = "author_cannot_activate"
# The waiting text is not the text that the user saw.
TEXT_CHANGED = "text_changed"


class ActivationRefused(Exception):
    """An activation that reststroke refuses, with the code of the reason."""

    def __init__(self, reason_code: str) -> None:
        self.reason_code = reason_code
        super().__init__(reason_code)


def activate_rule(
    rule: Rule,
    user: AbstractUser,
    *,
    effect: str,
    argument: str,
    value: str,
    daily_budget: int | None,
    start_date: date | None = None,
    end_date: date | None = None,
    mode: str = Rule.Mode.ACTIVE,
) -> RuleActivation:
    """Make the waiting text of the rule the text in force, and return the record.

    The rule is read again under a row lock, so of two activations at the same
    time only one counts. The right is checked first, then that a text waits,
    then that the user is not its author (a superuser may be), then that the
    waiting text is the one that the user saw: ``effect``, ``argument``,
    ``value``, ``daily_budget``, ``start_date``, ``end_date`` and ``mode`` are
    that text (CWE-367). The change of the rule and its record are in one transaction. A
    refusal writes nothing and raises ``ActivationRefused``. The text in force
    becomes the next version of the rule, kept in a ``RuleVersion``, and the
    record cites that version (#192).
    """
    with transaction.atomic():
        locked = Rule.objects.select_for_update().get(pk=rule.pk)
        if not can_write_rules(user, locked.tool):
            raise ActivationRefused(NO_RIGHT_TO_WRITE_RULES)
        if locked.proposed_by_id is None:
            raise ActivationRefused(NOTHING_WAITS)
        if user.pk == locked.proposed_by_id and not user.is_superuser:
            raise ActivationRefused(AUTHOR_CANNOT_ACTIVATE)
        if (
            effect != locked.proposed_effect
            or argument != locked.proposed_argument
            or value != locked.proposed_value
            or daily_budget != locked.proposed_daily_budget
            or start_date != locked.proposed_start_date
            or end_date != locked.proposed_end_date
            or mode != locked.proposed_mode
        ):
            raise ActivationRefused(TEXT_CHANGED)
        author_id = locked.proposed_by_id
        locked.effect = locked.proposed_effect
        locked.argument = locked.proposed_argument
        locked.value = locked.proposed_value
        locked.daily_budget = locked.proposed_daily_budget
        locked.start_date = locked.proposed_start_date
        locked.end_date = locked.proposed_end_date
        locked.mode = locked.proposed_mode
        locked.proposed_by = None
        locked.version += 1
        version = RuleVersion.objects.create(
            rule=str(locked.pk),
            number=locked.version,
            effect=locked.effect,
            argument=locked.argument,
            value=locked.value,
            daily_budget=locked.daily_budget,
            start_date=locked.start_date,
            end_date=locked.end_date,
            mode=locked.mode,
            author_id=author_id,
        )
        locked.in_force = version
        locked.save(
            update_fields=[
                "effect",
                "argument",
                "value",
                "daily_budget",
                "start_date",
                "end_date",
                "mode",
                "proposed_by",
                "version",
                "in_force",
            ]
        )
        return RuleActivation.objects.create(
            rule=str(locked.pk),
            rule_version=locked.version,
            actor=user,
            author_id=author_id,
            by_superuser_alone=user.pk == author_id,
        )
