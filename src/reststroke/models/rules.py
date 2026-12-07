from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from reststroke.models.base import _AppendOnlyModel
from reststroke.models.tools import Tool


class RuleText(models.Model):
    """The text of a rule: what it decides, on which calls, and when.

    An abstract model for the seven fields that a version in force
    (``RuleVersion``) and a waiting text (``WaitingRuleText``) both hold.
    "accept" gives "yes", "refuse" gives "no" and "ask" leaves the call to a
    person. An empty argument covers every call to the tool. Else the rule
    covers the calls whose argument has this name and exactly this text. An
    "accept" rule may have a daily budget: past it, each call waits for a
    person. A rule may have a start date and an end date (#193): outside them
    it has no effect. Both dates are included, and a day is a day of the
    default time zone (``TIME_ZONE``), as for the daily budget. A rule in
    "observation" mode (#194) changes the answer to no call: the audit records
    what it would have given for each call that it matches.

    This class defines no ``save()``, no ``delete()`` and no manager: with
    several bases, Django takes such a name from the first base class that
    has it, and it must not hide the append-only ones of ``RuleVersion``.
    """

    class Effect(models.TextChoices):
        ACCEPT = "accept", pgettext_lazy("rule", "Accept")
        REFUSE = "refuse", pgettext_lazy("rule", "Refuse")
        ASK = "ask", pgettext_lazy("rule", "Ask a person")

    class Mode(models.TextChoices):
        ACTIVE = "active", pgettext_lazy("rule", "Active")
        OBSERVATION = "observation", pgettext_lazy("rule", "Observation")

    effect = models.CharField(_("effect"), max_length=16, choices=Effect.choices)
    argument = models.CharField(
        _("argument name"),
        max_length=255,
        blank=True,
        help_text=_("Leave empty for a rule on every call to the tool."),
    )
    value = models.CharField(
        _("argument value"),
        max_length=255,
        blank=True,
        help_text=_("The rule covers a call whose argument is this exact text."),
    )
    daily_budget = models.PositiveIntegerField(
        _("daily budget"),
        null=True,
        blank=True,
        help_text=_(
            "Leave empty for no limit. Past this number of calls accepted by this "
            "rule since midnight (time zone of the host), each call waits for a "
            "person."
        ),
    )
    start_date = models.DateField(
        _("start date"),
        null=True,
        blank=True,
        help_text=_(
            "Leave empty for no start. The rule has no effect before this day. "
            "The day is a day of the time zone of the host, and it is included."
        ),
    )
    end_date = models.DateField(
        _("end date"),
        null=True,
        blank=True,
        help_text=_(
            "Leave empty for no end. The rule has no effect after this day. "
            "The day is a day of the time zone of the host, and it is included."
        ),
    )
    mode = models.CharField(
        _("mode"),
        max_length=16,
        choices=Mode.choices,
        default=Mode.ACTIVE,
        help_text=_(
            "In observation, the rule changes the answer to no call: the audit "
            "records what it would have given."
        ),
    )

    class Meta:
        abstract = True

    @classmethod
    def text_field_names(cls) -> tuple[str, ...]:
        """Return the names of the fields of the text, in the order of the class."""
        return tuple(field.name for field in cls._meta.get_fields())

    def clean(self) -> None:
        """Refuse a value with no argument name, and a budget on a rule that does not accept.

        Also refuse an end date before the start date.
        """
        errors = {}
        if self.value and not self.argument:
            errors["value"] = _("A value needs the name of an argument.")
        if self.daily_budget is not None and self.effect != RuleText.Effect.ACCEPT:
            errors["daily_budget"] = _('Only an "accept" rule has a daily budget.')
        if (
            self.start_date is not None
            and self.end_date is not None
            and self.end_date < self.start_date
        ):
            errors["end_date"] = _("The end date cannot be before the start date.")
        if errors:
            raise ValidationError(errors)


class Rule(models.Model):
    """A rule that answers the calls to one tool with no person.

    "accept" gives "yes", "refuse" gives "no" and "ask" leaves the call to a
    person. An empty argument covers every call to the tool. Else the rule
    covers the calls whose argument has this name and exactly this text. An
    "accept" rule may have a daily budget: past it, each call waits for a
    person. A rule may have a start date and an end date (#193): outside them
    it has no effect. Both dates are included, and a day is a day of the
    default time zone (``TIME_ZONE``), as for the daily budget. A rule in
    "observation" mode (#194) changes the answer to no call: the audit records
    what it would have given for each call that it matches.

    A rule holds two texts (#133). The text in force (``effect``, ``argument``,
    ``value``, ``daily_budget``, ``start_date``, ``end_date``, ``mode``) is
    the only one that decides calls; a rule never activated has an empty
    ``effect`` and decides nothing. ``version`` is the number of the text in
    force (#192): 0 before the first activation. The waiting text (the
    ``proposed_`` fields) is what the admin writes, and ``proposed_by`` is the
    person who wrote it, or None when nothing waits. Only
    ``activations.activate_rule()`` writes the text in force.
    """

    Effect = RuleText.Effect
    Mode = RuleText.Mode

    tool = models.ForeignKey(
        Tool,
        on_delete=models.CASCADE,
        related_name="rules",
        verbose_name=_("tool"),
    )
    effect = models.CharField(
        _("effect in force"),
        max_length=16,
        choices=Effect.choices,
        blank=True,
        default="",
        editable=False,
    )
    argument = models.CharField(
        _("argument name in force"),
        max_length=255,
        blank=True,
        editable=False,
    )
    value = models.CharField(
        _("argument value in force"),
        max_length=255,
        blank=True,
        editable=False,
    )
    daily_budget = models.PositiveIntegerField(
        _("daily budget in force"),
        null=True,
        blank=True,
        editable=False,
    )
    start_date = models.DateField(
        _("start date in force"), null=True, blank=True, editable=False
    )
    end_date = models.DateField(
        _("end date in force"), null=True, blank=True, editable=False
    )
    mode = models.CharField(
        _("mode in force"),
        max_length=16,
        choices=Mode.choices,
        default=Mode.ACTIVE,
        editable=False,
    )
    version = models.PositiveIntegerField(
        _("version in force"), default=0, editable=False
    )
    in_force = models.ForeignKey(
        "RuleVersion",
        on_delete=models.PROTECT,
        null=True,
        editable=False,
        related_name="+",
        verbose_name=_("version in force"),
    )
    proposed_effect = models.CharField(
        _("effect"), max_length=16, choices=Effect.choices
    )
    proposed_argument = models.CharField(
        _("argument name"),
        max_length=255,
        blank=True,
        help_text=_("Leave empty for a rule on every call to the tool."),
    )
    proposed_value = models.CharField(
        _("argument value"),
        max_length=255,
        blank=True,
        help_text=_("The rule covers a call whose argument is this exact text."),
    )
    proposed_daily_budget = models.PositiveIntegerField(
        _("daily budget"),
        null=True,
        blank=True,
        help_text=_(
            "Leave empty for no limit. Past this number of calls accepted by this "
            "rule since midnight (time zone of the host), each call waits for a "
            "person."
        ),
    )
    proposed_start_date = models.DateField(
        _("start date"),
        null=True,
        blank=True,
        help_text=_(
            "Leave empty for no start. The rule has no effect before this day. "
            "The day is a day of the time zone of the host, and it is included."
        ),
    )
    proposed_end_date = models.DateField(
        _("end date"),
        null=True,
        blank=True,
        help_text=_(
            "Leave empty for no end. The rule has no effect after this day. "
            "The day is a day of the time zone of the host, and it is included."
        ),
    )
    proposed_mode = models.CharField(
        _("mode"),
        max_length=16,
        choices=Mode.choices,
        default=Mode.ACTIVE,
        help_text=_(
            "In observation, the rule changes the answer to no call: the audit "
            "records what it would have given."
        ),
    )
    proposed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        editable=False,
        related_name="reststroke_proposed_rules",
        verbose_name=_("author of the waiting text"),
    )
    created_at = models.DateTimeField(_("created at"), default=timezone.now)

    class Meta:
        ordering = ("created_at", "pk")
        verbose_name = _("rule")
        verbose_name_plural = _("rules")

    def __str__(self) -> str:
        effect = self.effect or self.proposed_effect
        return f"{dict(Rule.Effect.choices).get(effect, '')}: {self.tool}"

    @property
    def state(self) -> str:
        """Return the state of the rule, as a translated label."""
        if not self.effect:
            return _("Waits for activation")
        if self.proposed_by_id is not None:
            return _("Active, a change waits")
        return _("Active")

    def clean(self) -> None:
        """Refuse a waiting value with no argument name, "accept" on a marked tool.

        Also refuse a waiting daily budget on a rule that does not accept, and
        a waiting end date before the waiting start date.
        """
        errors = {}
        if self.proposed_value and not self.proposed_argument:
            errors["proposed_value"] = _("A value needs the name of an argument.")
        if (
            self.proposed_effect == Rule.Effect.ACCEPT
            and self.tool_id is not None
            and self.tool.sends_data_out
        ):
            errors["proposed_effect"] = _(
                'A tool marked "sends data out" cannot have an "accept" rule.'
            )
        if (
            self.proposed_daily_budget is not None
            and self.proposed_effect != Rule.Effect.ACCEPT
        ):
            errors["proposed_daily_budget"] = _(
                'Only an "accept" rule has a daily budget.'
            )
        if (
            self.proposed_start_date is not None
            and self.proposed_end_date is not None
            and self.proposed_end_date < self.proposed_start_date
        ):
            errors["proposed_end_date"] = _(
                "The end date cannot be before the start date."
            )
        if errors:
            raise ValidationError(errors)


class RuleActivation(_AppendOnlyModel):
    """A record of who activated the waiting text of a rule (#133).

    Records are only added: the model refuses a change and a deletion. A
    record cites the rule by its pk as text, as an audit entry
    does, and copies no rule text. PROTECT keeps the records when a user is
    deleted. ``by_superuser_alone`` is true when a superuser activated the text
    that they wrote themselves; the constraint ties it to the actor and the
    author.
    """

    created_at = models.DateTimeField(_("time"), default=timezone.now)
    rule = models.CharField(_("rule"), max_length=255)
    rule_version = models.PositiveIntegerField(_("rule version"), null=True, blank=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reststroke_rule_activations",
        verbose_name=_("person who activated"),
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reststroke_activated_rule_texts",
        verbose_name=_("author of the text"),
    )
    by_superuser_alone = models.BooleanField(_("activated by a superuser alone"))

    class Meta:
        constraints = (
            models.CheckConstraint(
                condition=models.Q(by_superuser_alone=True, actor=models.F("author"))
                | (
                    models.Q(by_superuser_alone=False)
                    & ~models.Q(actor=models.F("author"))
                ),
                name="reststroke_activation_alone_means_actor_is_author",
            ),
        )
        ordering = ("created_at", "pk")
        verbose_name = _("rule activation")
        verbose_name_plural = _("rule activations")

    def __str__(self) -> str:
        return f"#{self.pk}"


class RuleVersion(RuleText, _AppendOnlyModel):
    """A text of a rule that was in force: one version, kept for the audit (#192).

    Versions are only added: the model refuses a change and a deletion, as the
    audit does. ``activations.activate_rule()`` adds one at each activation. A
    version cites its rule by the pk as text, with no foreign key, so it stays
    when a writer deletes the rule: an audit entry may cite it. ``author`` is
    the person who wrote the text; PROTECT keeps the version when a user is
    deleted. A rule that was in force before the versions came has a first
    version with no author when no activation record names one.
    """

    created_at = models.DateTimeField(_("time"), default=timezone.now)
    rule = models.CharField(_("rule"), max_length=255)
    number = models.PositiveIntegerField(_("version"))
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        related_name="reststroke_rule_versions",
        verbose_name=_("author of the text"),
    )

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("rule", "number"), name="reststroke_one_row_per_rule_version"
            ),
        )
        ordering = ("rule", "number")
        verbose_name = _("rule version")
        verbose_name_plural = _("rule versions")

    def __str__(self) -> str:
        return f"{self.rule}.{self.number}"


class WaitingRuleText(RuleText):
    """The text of a rule that waits for a second person to activate it (#133).

    A rule has at most one: the row exists while a text waits, and the
    activation deletes it. ``author`` is the person who wrote it; PROTECT
    keeps the row when a user is deleted, because the audit names the author
    of each version.
    """

    rule = models.OneToOneField(
        Rule,
        on_delete=models.CASCADE,
        related_name="waiting",
        verbose_name=_("rule"),
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reststroke_waiting_rule_texts",
        verbose_name=_("author of the waiting text"),
    )
    created_at = models.DateTimeField(_("created at"), default=timezone.now)

    class Meta:
        verbose_name = _("waiting rule text")
        verbose_name_plural = _("waiting rule texts")

    def __str__(self) -> str:
        return f"{self.rule_id}: {self.effect}"

    def clean(self) -> None:
        """Also refuse "accept" on a tool marked "sends data out".

        A rule with no tool yet passes, as does a text with no rule.
        """
        errors = {}
        try:
            super().clean()
        except ValidationError as error:
            errors = error.update_error_dict(errors)
        rule = getattr(self, "rule", None)
        if (
            self.effect == RuleText.Effect.ACCEPT
            and rule is not None
            and rule.tool_id is not None
            and rule.tool.sends_data_out
        ):
            errors["effect"] = [
                _('A tool marked "sends data out" cannot have an "accept" rule.')
            ]
        if errors:
            raise ValidationError(errors)
