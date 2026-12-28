from datetime import date
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.utils.text import format_lazy
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from reststroke.models.base import _AppendOnlyModel
from reststroke.models.tools import KindOfWork, Tool
from reststroke.utils.characters import is_hidden, show_hidden
from reststroke.utils.days import day_of, has_ended
from reststroke.utils.decimals import plain_decimal
from reststroke.utils.fingerprint import rule_text_fingerprint

TYPED_BY_A_PERSON = ("argument", "value", "kind")


def show_typed(name: str, value: Any) -> Any:
    """Return the value of a field of the text, in visible form for a typed text.

    The argument name and the value of a rule, and the name of a kind of work,
    are free text that no check keeps from a hidden character, so a page that
    shows them shows each such character as a visible escape.
    """
    return show_hidden(str(value)) if name in TYPED_BY_A_PERSON and value else value


def is_plain_text(text: str) -> bool:
    """Return whether a person can read ``text`` whole at the activation.

    It refuses a text that starts or ends with a space, one that holds a
    character that is not printable, and one that holds a character that
    ``is_hidden()`` flags because it shows as nothing, such as U+3164 HANGUL
    FILLER. The empty text passes: the caller decides whether it may be empty.
    """
    return (
        text == text.strip()
        and text.isprintable()
        and not any(is_hidden(character) for character in text)
    )


class RuleText(models.Model):
    """The text of a rule: what it decides, on which calls, and when.

    An abstract model for the fifteen fields that a version in force
    (``RuleVersion``) and a waiting text (``WaitingRuleText``) both hold.
    "accept" gives "yes", "refuse" gives "no" and "ask" leaves the call to a
    person. An empty argument covers every call to the tool. Else the rule
    covers the calls whose argument has this name and exactly this text
    (``value``), the default comparison. The comparison "ends with"
    covers the calls whose argument ends with one of ``texts``, one text on
    each line, ignoring the case of the ASCII letters as DNS does (RFC 4343);
    with ``negated`` it covers the calls whose argument ends with none of them.
    It needs an argument name and at least one text, no text is empty, its
    ``value`` is empty and it cannot have the effect "accept". The comparisons
    "at most", "at least" and "between" cover the calls whose argument is
    a number, or a text of digits with no leading zero, that is not above ``upper_bound``, not below
    ``lower_bound``, or between them. A bound counts as inside the range.
    Each of these comparisons needs an argument name and the bounds that it
    uses, and has no value, no texts and no "does not match"; only "between"
    can have the effect "accept", because a bound on one side also covers the
    far values on the other side. An
    "accept" rule may have a daily budget: past it, each call waits for a
    person. A rule may have a start date and an end date: outside them
    it has no effect. Both dates are included, and a day is a day of the
    default time zone (``TIME_ZONE``), as for the daily budget. A rule in
    "observation" mode changes the answer to no call: the audit records
    what it would have given for each call that it matches. An optional kind of
    work says what job the calls that cite this rule are: a call takes
    the kind of the version that its decision cites. The kind belongs to
    the text, so a change of the kind alone is a change of the text. An "ask"
    rule may have a sensitivity level, a whole number from 0: the calls
    that it covers can be decided only by a person whose right reaches that
    level. Level 0, the default, asks nothing more. Only an "ask" rule has a
    level above 0, because only "ask" leaves the call to a person; so no
    personal rule has one. An "ask" rule may also have a number of approvals,
    a whole number of at least 1: the calls that it covers need the
    acceptance of that number of distinct persons. 1, the default, asks nothing
    more, and only an "ask" rule has a higher number, for the same reason.
    The foreign key names the model by its class, not by a string: Django
    resolves a string only on a concrete model, and the admin builds form
    fields from this abstract one. ``related_name="+"`` avoids a clash between
    the two concrete models, and ``PROTECT`` keeps a kind that a text has.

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

    class Comparison(models.TextChoices):
        EXACT = "exact", pgettext_lazy("rule", "Is exactly the value")
        ENDS_WITH = "ends_with", pgettext_lazy("rule", "Ends with one of the texts")
        AT_MOST = "at_most", pgettext_lazy("rule", "Is at most the upper bound")
        AT_LEAST = "at_least", pgettext_lazy("rule", "Is at least the lower bound")
        BETWEEN = "between", pgettext_lazy("rule", "Is between the two bounds")

    NUMBER_COMPARISONS = (Comparison.AT_MOST, Comparison.AT_LEAST, Comparison.BETWEEN)

    ENDED = "ended"
    NOT_YET = "not_yet"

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
        help_text=_(
            "The rule covers a call whose argument is this exact text. Leave it "
            'empty for the other comparisons: "ends with" uses the texts, and the '
            "comparisons with bounds use the bounds."
        ),
    )
    comparison = models.CharField(
        _("comparison"),
        max_length=16,
        choices=Comparison.choices,
        default=Comparison.EXACT,
        help_text=_(
            "How the rule compares the argument: with the argument value, with the "
            "texts, or with a lower or an upper bound."
        ),
    )
    negated = models.BooleanField(
        _("does not match"),
        default=False,
        help_text=_(
            'Only for the comparison "ends with": the rule covers a call whose '
            "argument ends with none of the texts."
        ),
    )
    texts = models.TextField(
        _("texts"),
        blank=True,
        help_text=_(
            'Only for the comparison "ends with": one text on each line, for '
            "example @company.example. The case of the ASCII letters does not "
            "count. No line is empty."
        ),
    )
    lower_bound = models.DecimalField(
        _("lower bound"),
        max_digits=30,
        decimal_places=10,
        null=True,
        blank=True,
        help_text=_(
            'Only for the comparisons "at least" and "between": the lowest number '
            "that the rule covers. The bound itself is covered."
        ),
    )
    upper_bound = models.DecimalField(
        _("upper bound"),
        max_digits=30,
        decimal_places=10,
        null=True,
        blank=True,
        help_text=_(
            'Only for the comparisons "at most" and "between": the highest number '
            "that the rule covers. The bound itself is covered."
        ),
    )
    daily_budget = models.PositiveIntegerField(
        _("daily budget"),
        null=True,
        blank=True,
        help_text=_(
            "Leave empty for no limit. Past this number of calls accepted by this "
            "rule since midnight (time zone of the project), each call waits for a "
            "person."
        ),
    )
    start_date = models.DateField(
        _("start date"),
        null=True,
        blank=True,
        help_text=_(
            "Leave empty for no start. The rule has no effect before this day. "
            "The day is a day of the time zone of the project, and it is included."
        ),
    )
    end_date = models.DateField(
        _("end date"),
        null=True,
        blank=True,
        help_text=_(
            "Leave empty for no end. The rule has no effect after this day. "
            "The day is a day of the time zone of the project, and it is included."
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

    kind = models.ForeignKey(
        KindOfWork,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("kind of work"),
        help_text=_(
            "Leave empty for the kind of the tool. The kind of the calls that cite "
            "this rule. A change of the kind waits for a second person."
        ),
    )
    level = models.PositiveSmallIntegerField(
        _("sensitivity level"),
        default=0,
        help_text=_(
            'Only for an "ask" rule: the sensitivity level that the calls it covers '
            "get. 0 asks nothing more. A change of the level waits for a second "
            "person; only a superuser can activate a lower one."
        ),
    )
    approvals_needed = models.PositiveSmallIntegerField(
        _("approvals needed"),
        default=1,
        help_text=_(
            'Only for an "ask" rule: the number of different persons who must '
            "accept each call that it covers. 1 asks nothing more, and a tool that "
            "needs more keeps its own number. A change of the number waits for a "
            "second person; only a superuser can activate a lower one."
        ),
    )

    class Meta:
        abstract = True

    def text_lines(self) -> list[str]:
        """Return the texts of ``texts``, one for each line."""
        return self.texts.split("\n") if self.texts else []

    def asks_with_a_level(self) -> bool:
        """Return whether the text is "ask" with a sensitivity level above 0."""
        return self.effect == RuleText.Effect.ASK and self.level > 0

    def gives_requirements(self) -> bool:
        """Return whether the text is "ask" and asks for more than one plain decision.

        It has a sensitivity level above 0 or a number of approvals above 1.
        """
        return self.asks_with_a_level() or (
            self.effect == RuleText.Effect.ASK and self.approvals_needed > 1
        )

    def dates_state(self, today: date) -> str | None:
        """Return ``ENDED`` or ``NOT_YET`` when ``today`` is outside the dates, else None.

        Both dates are included.
        """
        if self.start_date is not None and today < self.start_date:
            return self.NOT_YET
        if has_ended(self.end_date, today):
            return self.ENDED
        return None

    @classmethod
    def text_field_names(cls) -> tuple[str, ...]:
        """Return the names of the fields of the text, in the order of the class."""
        return tuple(field.name for field in cls._meta.get_fields())

    def _stored_values(self) -> dict[str, Any]:
        """Return each field of the text as stored, in a form with one spelling.

        A bound is plain digits (``Decimal("100")`` just saved and
        ``100.0000000000`` read from the database give ``"100"``), a date is
        its ISO text and the kind is its pk. Each value goes through
        ``to_python()`` of its field first, so ``"5"`` and ``5`` agree.
        A bound with more than 10 decimals still differs after a read: the
        database rounds it, and the activation then fails closed.
        """
        values: dict[str, Any] = {}
        for name in RuleText.text_field_names():
            field = self._meta.get_field(name)
            value = field.value_from_object(self)
            if value is not None:
                value = field.to_python(value)
                if isinstance(value, Decimal):
                    value = plain_decimal(value)
                elif type(value) is date:
                    value = value.isoformat()
            values[name] = value
        return values

    def text_view(self) -> dict[str, Any]:
        """Return what a person reads of the text: each field, by name.

        The argument name, the value and the name of the kind of work show each
        hidden character as a visible escape, because a hidden character can
        make two different texts look the same. The other values are as the
        fingerprint reads them (see ``text_fingerprint()``), except the kind,
        which is its name and not its pk.
        """
        view = self._stored_values()
        if self.kind is not None:
            view["kind"] = self.kind.name
        return {name: show_typed(name, value) for name, value in view.items()}

    def text_fingerprint(self) -> str:
        """Return the fingerprint of the text, which covers each of its fields.

        A field added later is covered because the fields come from
        ``text_field_names()``. A field of a type that has no fingerprint raises
        ``TypeError``. The kind counts by its pk, so a rename of the kind does
        not change the fingerprint.
        """
        return rule_text_fingerprint(self._stored_values())

    def clean(self) -> None:
        """Refuse a value with no argument name, and a budget on a rule that does not accept.

        Also refuse a sensitivity level above 0 or a number of approvals above 1
        on a rule that does not ask, the number 0, and an end date before the
        start date.
        """
        errors: dict[str, Any] = {}
        if self.value and not self.argument:
            errors["value"] = _("A value needs the name of an argument.")
        errors.update(self._comparison_errors())
        if self.level and self.effect != RuleText.Effect.ASK:
            errors["level"] = _('Only an "ask" rule has a sensitivity level.')
        if self.approvals_needed < 1:
            errors["approvals_needed"] = _("A call needs at least one approval.")
        elif self.approvals_needed > 1 and self.effect != RuleText.Effect.ASK:
            errors["approvals_needed"] = _(
                'Only an "ask" rule can need more than one approval.'
            )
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

    def _comparison_errors(self) -> dict[str, Any]:
        errors = self._bound_errors()
        if self.comparison == RuleText.Comparison.EXACT:
            if self.texts:
                errors["texts"] = _('Only the comparison "ends with" has texts.')
            if self.negated:
                errors["negated"] = _(
                    'Only the comparison "ends with" can be "does not match".'
                )
            return errors
        if self.comparison in RuleText.NUMBER_COMPARISONS:
            return errors | self._number_errors()
        if not self.argument:
            errors["argument"] = _('The comparison "ends with" needs an argument name.')
        if self.value:
            errors["value"] = _(
                'The comparison "ends with" uses the texts, not the value.'
            )
        if self.effect == RuleText.Effect.ACCEPT:
            errors["effect"] = _(
                'The comparison "ends with" cannot have the effect "accept".'
            )
        lines = self.text_lines()
        if not lines or "" in lines:
            errors["texts"] = _(
                'The comparison "ends with" needs at least one text, and no text '
                "may be empty."
            )
        elif not all(is_plain_text(line) for line in lines):
            errors["texts"] = _(
                "No text may start or end with a space, or hold a character that "
                "a person cannot see: they could not read it at the activation."
            )
        return errors

    def _bound_errors(self) -> dict[str, Any]:
        """Refuse a bound that the comparison does not use."""
        errors: dict[str, Any] = {}
        uses_lower = self.comparison in (
            RuleText.Comparison.AT_LEAST,
            RuleText.Comparison.BETWEEN,
        )
        uses_upper = self.comparison in (
            RuleText.Comparison.AT_MOST,
            RuleText.Comparison.BETWEEN,
        )
        if self.lower_bound is not None and not uses_lower:
            errors["lower_bound"] = _(
                'Only the comparisons "at least" and "between" have a lower bound.'
            )
        if self.upper_bound is not None and not uses_upper:
            errors["upper_bound"] = _(
                'Only the comparisons "at most" and "between" have an upper bound.'
            )
        return errors

    def _number_errors(self) -> dict[str, Any]:
        errors: dict[str, Any] = {}
        comparison = self.comparison
        if not self.argument:
            errors["argument"] = _("A comparison with bounds needs an argument name.")
        if self.value:
            errors["value"] = _(
                "A comparison with bounds uses the bounds, not the value."
            )
        if self.texts:
            errors["texts"] = _('Only the comparison "ends with" has texts.')
        if self.negated:
            errors["negated"] = _(
                'Only the comparison "ends with" can be "does not match".'
            )
        if comparison != RuleText.Comparison.AT_MOST and self.lower_bound is None:
            errors["lower_bound"] = _("The comparison needs a lower bound.")
        if comparison != RuleText.Comparison.AT_LEAST and self.upper_bound is None:
            errors["upper_bound"] = _("The comparison needs an upper bound.")
        if (
            comparison == RuleText.Comparison.BETWEEN
            and self.lower_bound is not None
            and self.upper_bound is not None
            and Decimal(self.lower_bound) > Decimal(self.upper_bound)
        ):
            errors["lower_bound"] = _(
                "The lower bound cannot be above the upper bound."
            )
        if (
            comparison != RuleText.Comparison.BETWEEN
            and self.effect == RuleText.Effect.ACCEPT
        ):
            errors["effect"] = _(
                'Only the comparison "between" can have the effect "accept": a '
                "bound on one side also covers the far values on the other side."
            )
        return errors


class Rule(models.Model):
    """A rule that answers the calls to one tool, for every person or for one.

    "accept" gives "yes", "refuse" gives "no" and "ask" leaves the call to a
    person. An empty argument covers every call to the tool. Else the rule
    covers the calls whose argument has this name and exactly this text, or,
    with the comparison "ends with", the calls whose argument ends with
    one of its texts (or with none of them, when it is negated), or, with
    "at most", "at least" or "between", the calls whose argument is a
    number inside the bounds; see ``RuleText``. An
    "accept" rule may have a daily budget: past it, each call waits for a
    person. A rule may have a start date and an end date: outside them
    it has no effect. Both dates are included, and a day is a day of the
    default time zone (``TIME_ZONE``), as for the daily budget. A rule in
    "observation" mode changes the answer to no call: the audit records
    what it would have given for each call that it matches.

    A rule holds two texts, and the rule itself holds neither. The text
    in force is the ``RuleVersion`` that ``in_force`` points to; it is
    the only one that decides calls, and a rule never activated has none, so
    it decides nothing. The waiting text is the ``waiting`` row
    (``WaitingRuleText``), which the admin, the page of the proposals and
    ``make_personal_rule()`` write and which exists only while a text waits.
    Only ``activations.activate_rule()`` sets ``in_force``.

    An optional ``person`` is the requester that the rule covers: a rule
    with a person decides the calls of this requester only, and a rule with no
    person, as every rule written in the admin, covers every requester. The
    person is set once, when the rule is made; PROTECT keeps the rule when a
    user is deleted, as for the other links to the user.
    """

    Effect = RuleText.Effect
    Mode = RuleText.Mode
    Comparison = RuleText.Comparison

    tool = models.ForeignKey(
        Tool,
        on_delete=models.CASCADE,
        related_name="rules",
        verbose_name=_("tool"),
    )
    in_force = models.ForeignKey(
        "RuleVersion",
        on_delete=models.PROTECT,
        null=True,
        editable=False,
        related_name="+",
        verbose_name=_("version in force"),
    )
    person = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        editable=False,
        related_name="reststroke_personal_rules",
        verbose_name=_("person covered"),
    )
    created_at = models.DateTimeField(_("created at"), default=timezone.now)

    class Meta:
        ordering = ("created_at", "pk")
        verbose_name = _("rule")
        verbose_name_plural = _("rules")

    def __str__(self) -> str:
        waiting = getattr(self, "waiting", None)
        text = self.in_force or waiting
        effect = text.get_effect_display() if text else ""
        return f"{effect} · {self.tool}"

    @property
    def state(self) -> str:
        """Return the state of the rule today, as a translated label.

        A text in force that has ended, is not yet in force or is in
        observation decides no call, so the state says it. Today is the day
        of the default time zone, the day that decides the calls.
        """
        text = self.in_force
        if text is None:
            return _("Waits for activation")
        dates = text.dates_state(day_of(timezone.now()))
        if dates == RuleText.ENDED:
            state = _("Ended")
        elif dates == RuleText.NOT_YET:
            state = _("Not yet in force")
        elif text.mode == RuleText.Mode.OBSERVATION:
            state = _("In observation")
        else:
            state = _("Active")
        if getattr(self, "waiting", None) is not None:
            return format_lazy(_("{state}, a change waits"), state=state)
        return state


class RuleActivation(_AppendOnlyModel):
    """A record of who activated the waiting text of a rule.

    Records are only added: the model refuses a change and a deletion, except in the purge. A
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


class RuleRemoval(_AppendOnlyModel):
    """A record that a rule was removed.

    Records are only added: the model refuses a change and a deletion, except in the purge. The
    record cites the rule by its pk as text, as ``RuleActivation`` and
    ``RuleVersion`` do, and holds no link to the tool: it copies the server and
    tool names, because a link locks the tool row at the commit and breaks when
    the same delete removes the tool. ``rule_version`` is the number of the
    version in force, empty for a rule never activated. ``person`` is the person
    that the rule covered, empty for a rule with no person: no version holds it.
    ``actor`` is empty when reststroke does not know who acted, as for a delete
    in code or a rule that goes with its tool. PROTECT keeps the records when a
    user is deleted.

    A refused removal deletes nothing and writes no record. A delete in raw SQL
    or in a data migration, whose historical models have no receiver, writes no
    record and takes no lock of the rule row first. So it can end in a deadlock
    with an activation of a rule of the same tool: PostgreSQL ends one of the
    two transactions, and that one writes nothing.
    """

    created_at = models.DateTimeField(_("time"), default=timezone.now)
    rule = models.CharField(_("rule"), max_length=255)
    rule_version = models.PositiveIntegerField(_("rule version"), null=True, blank=True)
    server_name = models.CharField(_("server"), max_length=255)
    tool_name = models.CharField(_("name"), max_length=255)
    person = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        related_name="reststroke_removed_personal_rules",
        verbose_name=_("person covered"),
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        related_name="reststroke_rule_removals",
        verbose_name=_("person who removed"),
    )

    class Meta:
        ordering = ("created_at", "pk")
        verbose_name = _("rule removal")
        verbose_name_plural = _("rule removals")

    def __str__(self) -> str:
        return f"#{self.pk}"


class RuleVersion(RuleText, _AppendOnlyModel):
    """A text of a rule that was in force: one version, kept for the audit.

    Versions are only added: the model refuses a change and a deletion, except in the purge, as the
    audit does. ``activations.activate_rule()`` adds one at each activation. The
    version in force of a rule is the one that ``Rule.in_force`` points to; a
    waiting text is not a version but its own row (``WaitingRuleText``). A
    version cites its rule by the pk as text, with no foreign key, so it stays
    when a writer deletes the rule: an audit entry may cite it. ``author`` is
    the person who wrote the text; PROTECT keeps the version when a user is
    deleted.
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
    """The text of a rule that waits for a second person to activate it.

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
        return f"{self.rule_id} · {self.get_effect_display()}"

    def clean(self) -> None:
        """Also refuse "accept" on a tool marked "sends data out".

        A rule with a person keeps its definition: the effect "accept",
        no argument and no budget. A rule with no tool yet passes, as does a
        text with no rule.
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
        if rule is not None and rule.person_id is not None:
            errors.update(self._personal_errors())
        if errors:
            raise ValidationError(errors)

    def _personal_errors(self) -> dict[str, Any]:
        errors = {}
        if self.effect != RuleText.Effect.ACCEPT:
            errors["effect"] = [_('A personal rule has the effect "accept".')]
        if self.argument:
            errors["argument"] = [_("A personal rule has no argument.")]
        if self.daily_budget is not None:
            errors["daily_budget"] = [_("A personal rule has no daily budget.")]
        return errors
