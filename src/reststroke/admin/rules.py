from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any

from django import forms
from django.contrib import admin, messages
from django.contrib.admin.utils import display_for_field, unquote
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import MaxValueValidator
from django.db.models import BigIntegerField, Case, QuerySet, When
from django.db.models.fields.related import ForeignKey
from django.db.models.functions import Cast
from django.forms import ModelChoiceField, ModelForm
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import URLPattern, path, reverse
from django.utils import formats, timezone
from django.utils.html import format_html
from django.utils.safestring import SafeString
from django.utils.text import format_lazy, normalize_newlines
from django.utils.translation import gettext_lazy as _

from reststroke.admin.base import _KindFilter, _ReadOnlyAdmin, with_zone_name
from reststroke.admin.shown import (
    ShownNamesAdmin,
    ShownRelatedFilter,
    shown_label,
    with_shown_labels,
)
from reststroke.models import (
    Rule,
    RuleActivation,
    RuleRemoval,
    RuleText,
    RuleVersion,
    Tool,
    WaitingRuleText,
)
from reststroke.right_entries import acting_as
from reststroke.rights import (
    can_write_rules,
    only_a_superuser_decides,
    persons_who_may_decide,
    rule_tools,
)
from reststroke.rules.activations import (
    AUTHOR_CANNOT_ACTIVATE,
    NO_RIGHT_TO_WRITE_RULES,
    NOTHING_WAITS,
    TEXT_CHANGED,
    WEAKER_TEXT_NEEDS_SUPERUSER,
    ActivationRefused,
    activate_rule,
)
from reststroke.rules.personal import may_remove_personal_rule
from reststroke.rules.weakening import weaker_fields
from reststroke.utils.characters import show_hidden
from reststroke.utils.days import day_of

_ACTIVATION_MESSAGES = {
    NO_RIGHT_TO_WRITE_RULES: _("You cannot write the rules on the tool of this rule."),
    NOTHING_WAITS: _("No text waits for activation on this rule."),
    AUTHOR_CANNOT_ACTIVATE: _("You wrote this text: a second person must activate it."),
    TEXT_CHANGED: _("The waiting text changed. Read it again before you activate it."),
    WEAKER_TEXT_NEEDS_SUPERUSER: _(
        "This text can lower the sensitivity level or the number of approvals "
        "of the calls: only a superuser can activate it."
    ),
}


def _activation_field(name: str) -> forms.Field:
    """Return the form field of a field of the text; a free text keeps its spaces."""
    field = RuleText._meta.get_field(name).formfield()
    if isinstance(field, forms.CharField):
        field.strip = False
    return field


class _ActivationForm(forms.Form):
    """The waiting text that the activation page showed, sent back."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        for name in RuleText.text_field_names():
            self.fields[name] = _activation_field(name)

    def clean_texts(self) -> str:
        """Return the texts with an LF for each line break, as a browser sends them.

        A browser turns each line break of a form field into CR LF, also in a
        hidden input, while the stored text has LF only. The compare with the
        stored text then reads the same text on both sides; the stored text is
        never changed.
        """
        return normalize_newlines(self.cleaned_data["texts"])


def _plain(value: object) -> object:
    """Return a number as plain digits: the template would localize it.

    A French page would write the comma of the language in the hidden input,
    and the form of the activation reads a point only. The change page also
    starts from plain digits: a stored bound would show as ``0E-10`` or
    ``100.0000000000``.
    """
    if isinstance(value, Decimal):
        text = format(value, "f")
        return text.rstrip("0").rstrip(".") if "." in text else text
    return value


_BOUNDS = ("lower_bound", "upper_bound")


def _display_value(field: Any, value: Any, empty: str) -> Any:
    """Return a value as the admin shows it; a bound has no zeros at the end.

    ``display_for_field()`` writes a bound with the 10 decimals of its column.
    The digits come from ``_plain()``, because ``Decimal.normalize()`` rounds at
    28 digits and a bound holds 30; the number format of the language is kept.
    """
    if field.name in _BOUNDS and isinstance(value, Decimal):
        plain = Decimal(str(_plain(value)))
        return formats.number_format(
            plain, decimal_pos=max(0, -plain.as_tuple().exponent)
        )
    return display_for_field(value, field, empty)


_TYPED_BY_A_PERSON = ("argument", "value", "kind")


def _shown(name: str, value: Any) -> Any:
    """Return the value of a field of the text, in visible form for a typed text.

    The argument name and the value of a rule, and the name of a kind of work,
    are free text that no check keeps from a hidden character, so a page that
    shows them shows each such character as a visible escape. Only the inputs
    of a form hold them raw.
    """
    return show_hidden(str(value)) if name in _TYPED_BY_A_PERSON and value else value


def _activation_rows(rule: Rule) -> list[dict[str, Any]]:
    """Return a row for each field of the text: label, both texts, hidden value."""
    rows = []
    for name in RuleText.text_field_names():
        field = RuleText._meta.get_field(name)
        waiting = getattr(rule.waiting, name)
        shown = []
        for value in (getattr(rule.in_force, name, None), waiting):
            if field.choices and value:
                value = dict(field.flatchoices).get(value, value)
            elif isinstance(value, bool):
                value = _("Yes") if value else _("No")
            shown.append("" if value is None else _shown(name, _plain(value)))
        if isinstance(waiting, date):
            waiting = waiting.isoformat()
        elif isinstance(field, ForeignKey):
            waiting = field.value_from_object(rule.waiting)
        else:
            waiting = _plain(waiting)
        rows.append(
            {
                "name": name,
                "label": field.verbose_name,
                "in_force": shown[0],
                "waiting": shown[1],
                "hidden": "" if waiting is None else waiting,
            }
        )
    return rows


_IN_FORCE_PREFIX = "in_force_"
_IN_FORCE_FIELDS = tuple(
    f"{_IN_FORCE_PREFIX}{name}" for name in ("version", *RuleText.text_field_names())
)
_WAITING_PREFIX = "waiting_"
_WAITING_FIELDS = tuple(
    f"{_WAITING_PREFIX}{name}" for name in RuleText.text_field_names()
)


def _decider_notices(tool: Tool, waiting: WaitingRuleText) -> dict[str, Any]:
    """Return the notices of the activation page on who decides the calls.

    They apply to an "ask" text, active, that is not ended: it covers calls
    today or later. Only one shows. ``only_a_superuser_decides``: no right on
    the tool covers the level of the text, so only a superuser decides. Else
    ``too_few_deciders``: the text asks for several approvals and fewer
    persons than the call needs (``persons_who_may_decide()``) may decide the
    calls that it covers, so a call waits until its deadline unless superusers
    give the missing approvals. The number to reach is the larger of the number
    of the text and the one of the tool, which the calls get as well
    (``call_requirements()``).
    Both are notices: they block nothing, and the groups change at any time.

    Args:
        tool: The tool of the rule.
        waiting: The text that the page activates.

    Returns:
        The template context: ``only_a_superuser_decides``, ``too_few_deciders``
        (the number of persons, or ``None``) and ``approvals_to_reach``.
    """
    covers = (
        waiting.mode == RuleText.Mode.ACTIVE
        and waiting.effect == RuleText.Effect.ASK
        and waiting.dates_state(day_of(timezone.now())) != RuleText.ENDED
    )
    superuser_only = (
        covers
        and waiting.asks_with_a_level()
        and only_a_superuser_decides(tool, waiting.level)
    )
    persons = None
    approvals = max(waiting.approvals_needed, tool.approvals_needed)
    if covers and not superuser_only and waiting.approvals_needed > 1:
        count = persons_who_may_decide(tool.pk, waiting.level)
        if count < approvals:
            persons = count
    return {
        "only_a_superuser_decides": superuser_only,
        "too_few_deciders": persons,
        "approvals_to_reach": approvals,
    }


class _RuleFormBase(forms.ModelForm):
    """The form of a rule: the tool, and the fields of its waiting text.

    The fields of the waiting text come from ``RuleText`` and are not fields of
    ``Rule``, so the form checks them with ``WaitingRuleText.clean()`` and puts
    each error on its field. They start from the waiting text, else from the
    text in force.
    """

    class Meta:
        model = Rule
        fields = ("tool",)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        source = getattr(self.instance, "waiting", None) or self.instance.in_force
        if source is not None:
            for name in RuleText.text_field_names():
                self.initial[f"{_WAITING_PREFIX}{name}"] = _plain(getattr(source, name))

    def waiting_text(self) -> dict[str, Any]:
        """Return the values of the waiting fields that passed their checks."""
        return {
            name: self.cleaned_data[f"{_WAITING_PREFIX}{name}"]
            for name in RuleText.text_field_names()
            if f"{_WAITING_PREFIX}{name}" in self.cleaned_data
        }

    def clean_waiting_texts(self) -> str:
        """Return the texts with an LF for each line break.

        A browser sends CR LF for each line break of a field, and a lone CR is
        also a line break for a person, so the stored text has LF only and
        the page and the rule read the same lines.
        """
        return normalize_newlines(self.cleaned_data["waiting_texts"])

    def clean(self) -> dict[str, Any]:
        """Check the waiting text as a whole, on the tool of the rule.

        A rule with no tool yet passes the check of the tool, because the
        waiting fields are also checked when the tool field failed. A field that
        failed its own check keeps that error only, because a value that did not
        parse reads as missing in the check of the whole text.
        """
        cleaned = super().clean()
        tool = cleaned.get("tool") or getattr(self.instance, "tool", None)
        try:
            WaitingRuleText(
                rule=Rule(tool=tool, person_id=self.instance.person_id),
                **self.waiting_text(),
            ).clean()
        except ValidationError as error:
            for name, errors in error.error_dict.items():
                field = f"{_WAITING_PREFIX}{name}"
                if field not in self.errors:
                    self.add_error(field, errors)
        return cleaned


_DAY_FIELDS = ("daily_budget", "start_date", "end_date")


def _waiting_formfield(name: str) -> forms.Field:
    """Return the form field of a text field, with the maximum of the model field.

    The help text of a field of a day adds the name of the time zone of the
    project: ``TIME_ZONE`` is not in the model, so no migration depends on it.

    ``formfield()`` of an integer field gives its minimum only; the maximum
    (2147483647 for a positive integer) is in the validators of the model
    field, and the waiting form never calls ``full_clean()`` on the text.
    """
    model_field = RuleText._meta.get_field(name)
    maxima = [
        validator.limit_value
        for validator in model_field.validators
        if isinstance(validator, MaxValueValidator)
    ]
    field = with_shown_labels(
        model_field.formfield(**({"max_value": min(maxima)} if maxima else {}))
    )
    if name in _DAY_FIELDS:
        field.help_text = with_zone_name(field.help_text)
    return field


def _day_help_texts(*prefixes: str) -> dict[str, Any]:
    """Return the help text of each field of a day under each prefix, with the zone.

    A row that the admin shows read-only takes its help text from ``help_texts``
    of the form, else from the model field of that name, and a name that is not
    a model field gets none. So each read-only row of a day names the time zone
    of the project through this dict, as the inputs of the waiting text do.
    """
    return {
        f"{prefix}{name}": with_zone_name(RuleText._meta.get_field(name).help_text)
        for prefix in prefixes
        for name in _DAY_FIELDS
    }


# One declared field for each field of the text, named with the prefix.
_RuleForm = type(
    "_RuleForm",
    (_RuleFormBase,),
    {
        f"{_WAITING_PREFIX}{name}": _waiting_formfield(name)
        for name in RuleText.text_field_names()
    },
)


class _InForceFilter(admin.ChoicesFieldListFilter):
    """A filter on a field of the version in force, titled as the column is."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.title = format_lazy(_("{field} in force"), field=self.title)


class _WaitingKindFilter(ShownRelatedFilter):
    """A filter on the kind of the waiting text, titled so, with no empty choice.

    The empty choice would also list each rule that has no waiting text, so the
    filter offers only the kinds.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.title = format_lazy(_("{field} waiting"), field=self.title)

    @property
    def include_empty_choice(self) -> bool:
        return False


@admin.register(Rule)
class RuleAdmin(ShownNamesAdmin):
    """Sets the rules on the tools.

    The model permissions are not enough: a person also needs a right to write
    rules on the tool of the rule. No bulk action, so each delete checks its tool.
    The form writes only the waiting text of a rule, in its own row; the text
    in force changes by activation, and a change never saves the rule.
    """

    shown_fields = ("tool",)

    actions = None
    form = _RuleForm
    list_display = (
        "tool",
        "covered_person",
        "state",
        *_IN_FORCE_FIELDS[1:],
        "created_at",
    )
    list_filter = (
        ("in_force__effect", _InForceFilter),
        ("in_force__mode", _InForceFilter),
        ("waiting__kind", _WaitingKindFilter),
        "tool",
    )
    list_select_related = (
        "tool",
        "waiting",
        "waiting__kind",
        "in_force",
        "in_force__kind",
        "person",
    )

    @admin.display(description=_("state"))
    def state(self, obj: Rule) -> str:
        """Show the state of the rule under a translated column label."""
        return obj.state

    def get_fields(self, request: HttpRequest, obj: Rule | None = None) -> list[str]:
        """Show the waiting text; on a change, also the text in force."""
        if obj is None:
            return ["tool", *_WAITING_FIELDS]
        return [
            self.shown("tool", link=True),
            "covered_person",
            *_IN_FORCE_FIELDS,
            *_WAITING_FIELDS,
            "waiting_author",
            "activation",
        ]

    def get_form(
        self, request: HttpRequest, obj: Rule | None = None, **kwargs: Any
    ) -> type[ModelForm]:
        """Name the time zone in the help text of each read-only row of a day."""
        kwargs["help_texts"] = {
            **_day_help_texts(_IN_FORCE_PREFIX, _WAITING_PREFIX),
            **kwargs.get("help_texts", {}),
        }
        return super().get_form(request, obj, **kwargs)

    def get_readonly_fields(
        self, request: HttpRequest, obj: Rule | None = None
    ) -> list[str]:
        """Keep the tool and the text in force out of the change form.

        A person who cannot change the rule sees the waiting text read-only.
        """
        if obj is None:
            return []
        shown = [] if self.has_change_permission(request, obj) else _WAITING_FIELDS
        return [
            self.shown("tool", link=True),
            "covered_person",
            *_IN_FORCE_FIELDS,
            *shown,
            "waiting_author",
            "activation",
        ]

    @admin.display(description=_("person covered"), ordering="person")
    def covered_person(self, obj: Rule) -> str:
        """Show the person that a personal rule covers, with hidden characters visible."""
        return "" if obj.person is None else shown_label(obj.person)

    @admin.display(description=_("author of the waiting text"))
    def waiting_author(self, obj: Rule) -> str:
        """Show the person who wrote the waiting text, if one waits."""
        waiting = getattr(obj, "waiting", None)
        return "" if waiting is None else shown_label(waiting.author)

    @admin.display(description=_("activation"))
    def activation(self, obj: Rule) -> SafeString | str:
        """Link to the activation page when a text waits."""
        if getattr(obj, "waiting", None) is None:
            return ""
        url = reverse("admin:reststroke_rule_activate", args=[obj.pk])
        return format_html('<a href="{}">{}</a>', url, _("Activate the waiting text"))

    def get_urls(self) -> list[URLPattern]:
        """Put the activation page before the patterns of Django.

        They match nearly any path, so a custom path added after would not be
        reached.
        """
        custom = path(
            "<path:object_id>/activate/",
            self.admin_site.admin_view(self.activate_view),
            name="reststroke_rule_activate",
        )
        return [custom, *super().get_urls()]

    def activate_view(self, request: HttpRequest, object_id: str) -> HttpResponse:
        """Show the waiting text, and activate it on a POST.

        A rule with no waiting text shows no page: the person goes back to the
        change page with the refusal message.

        The POST carries the text that the page showed. The service refuses it
        when the waiting text changed since. A rule that is gone gives the
        usual not-found page.
        """
        rule = self.get_object(request, unquote(object_id))
        if rule is None:
            raise Http404
        if not self.has_change_permission(request, rule):
            raise PermissionDenied
        change_url = reverse("admin:reststroke_rule_change", args=[rule.pk])
        if request.method == "POST":
            form = _ActivationForm(request.POST)
            try:
                if not form.is_valid():
                    raise ActivationRefused(TEXT_CHANGED)
                activate_rule(rule, request.user, form.cleaned_data)
            except ActivationRefused as refused:
                self.message_user(
                    request,
                    str(_ACTIVATION_MESSAGES[refused.reason_code]),
                    messages.ERROR,
                )
            except Rule.DoesNotExist:
                raise Http404 from None
            else:
                state = Rule.objects.select_related("in_force").get(pk=rule.pk).state
                self.message_user(
                    request,
                    str(
                        format_lazy(
                            _("The text is activated. State of the rule: {state}."),
                            state=state,
                        )
                    ),
                    messages.SUCCESS,
                )
            return HttpResponseRedirect(change_url)
        waiting = getattr(rule, "waiting", None)
        if waiting is None:
            self.message_user(
                request, str(_ACTIVATION_MESSAGES[NOTHING_WAITS]), messages.ERROR
            )
            return HttpResponseRedirect(change_url)
        is_author = waiting.author_id == request.user.pk
        weaker = weaker_fields(rule.in_force, waiting)
        context = {
            **self.admin_site.each_context(request),
            "title": _("Activate a rule"),
            "opts": self.opts,
            "original": rule,
            "rule": rule,
            "rows": _activation_rows(rule),
            "author": shown_label(waiting.author),
            "alone": is_author and request.user.is_superuser,
            "second_person_needed": is_author and not request.user.is_superuser,
            "weaker_fields": ", ".join(
                str(RuleText._meta.get_field(name).verbose_name) for name in weaker
            ),
            "superuser_needed": bool(weaker) and not request.user.is_superuser,
            **_decider_notices(rule.tool, waiting),
        }
        return TemplateResponse(request, "admin/reststroke/rule/activate.html", context)

    def save_model(
        self, request: HttpRequest, obj: Rule, form: _RuleForm, change: bool
    ) -> None:
        """Save the waiting text and its author, never the rule on a change.

        A change saves no ``Rule``, so an activation that commits between the
        read and the save is not overwritten. The waiting row is locked, so an
        edit waits for an activation of the rule; a row that the activation
        deleted meanwhile is made again, so the edit waits for the next
        activation. A change that alters no waiting field writes nothing and
        keeps the author.
        """
        if not change:
            super().save_model(request, obj, form, change)
        elif not any(name in form.changed_data for name in _WAITING_FIELDS):
            return
        WaitingRuleText.objects.update_or_create(
            rule=obj, defaults={"author": request.user, **form.waiting_text()}
        )

    def delete_model(self, request: HttpRequest, obj: Rule) -> None:
        """Lock the rule row, check the delete right on it, then delete the rule.

        An activation locks the rule row, then the waiting row, and the delete
        removes the waiting row first. The lock keeps the order of the
        activation, so the two cannot deadlock: the delete waits. The admin
        checked the right on the rule as read before the lock, so an activation
        that committed meanwhile can have put a "refuse" or "ask" text in force:
        the right is checked again on the locked rule. A refusal raises, so that
        the transaction of the delete view also rolls back the deletion log.

        Raises:
            PermissionDenied: The rule as stored refuses the delete to this person.
        """
        locked = Rule.objects.select_for_update().filter(pk=obj.pk).first()
        if locked is not None and not self.has_delete_permission(request, locked):
            raise PermissionDenied
        with acting_as(request.user):
            super().delete_model(request, obj)

    def has_add_permission(self, request: HttpRequest) -> bool:
        """Allow an addition to a person with a right on at least one tool."""
        return super().has_add_permission(request) and rule_tools(request.user).exists()

    def has_change_permission(
        self, request: HttpRequest, obj: Rule | None = None
    ) -> bool:
        """Allow a change to a person with the right on the tool of the rule."""
        return super().has_change_permission(request, obj) and (
            obj is None or can_write_rules(request.user, obj.tool)
        )

    def has_delete_permission(
        self, request: HttpRequest, obj: Rule | None = None
    ) -> bool:
        """Allow a deletion to a person with the right on the tool of the rule.

        Only a superuser deletes an active "refuse" or "ask" rule, because its
        deletion can let an "accept" rule apply to calls that it stopped. A
        personal rule goes to ``may_remove_personal_rule()``: its person,
        a person with the right on its tool, or a superuser.
        """
        if not super().has_delete_permission(request, obj):
            return False
        if obj is None:
            return True
        if obj.person_id is not None:
            return may_remove_personal_rule(request.user, obj)
        in_force = obj.in_force
        if (
            in_force is not None
            and in_force.effect in (Rule.Effect.REFUSE, Rule.Effect.ASK)
            and not request.user.is_superuser
        ):
            return False
        return can_write_rules(request.user, obj.tool)

    def formfield_for_foreignkey(
        self, db_field: ForeignKey, request: HttpRequest, **kwargs: object
    ) -> ModelChoiceField | None:
        """Offer only the tools on which the person can write rules."""
        if db_field.name == "tool":
            kwargs["queryset"] = rule_tools(request.user)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


def _waiting_display(name: str) -> Callable[[RuleAdmin, Rule], str]:
    """Return the read-only display of a field of the waiting text, with its label."""

    @admin.display(description=RuleText._meta.get_field(name).verbose_name)
    def display(self: RuleAdmin, obj: Rule) -> str:
        waiting = getattr(obj, "waiting", None)
        if waiting is None:
            return ""
        return _shown(
            name,
            _display_value(
                RuleText._meta.get_field(name),
                getattr(waiting, name),
                self.get_empty_value_display(),
            ),
        )

    return display


for _name in RuleText.text_field_names():
    setattr(RuleAdmin, f"{_WAITING_PREFIX}{_name}", _waiting_display(_name))


def _in_force_display(name: str) -> Callable[[RuleAdmin, Rule], object]:
    """Return the read-only display of a field of the text in force, with its label.

    A rule never activated shows an empty cell.
    """
    field = RuleText._meta.get_field(name)

    @admin.display(
        description=format_lazy(_("{field} in force"), field=field.verbose_name),
        ordering=f"in_force__{name}",
    )
    def display(self: RuleAdmin, obj: Rule) -> object:
        text = obj.in_force
        if text is None:
            return ""
        return _shown(
            name,
            _display_value(field, getattr(text, name), self.get_empty_value_display()),
        )

    return display


@admin.display(description=_("version in force"))
def _version_in_force(self: RuleAdmin, obj: Rule) -> int | str:
    """Show the number of the version in force, empty before the first activation."""
    return "" if obj.in_force is None else obj.in_force.number


setattr(RuleAdmin, f"{_IN_FORCE_PREFIX}version", _version_in_force)
for _name in RuleText.text_field_names():
    setattr(RuleAdmin, f"{_IN_FORCE_PREFIX}{_name}", _in_force_display(_name))


@admin.register(RuleActivation)
class RuleActivationAdmin(_ReadOnlyAdmin):
    """Shows who activated each rule text, with filters."""

    shown_fields = (
        "rule",
        "actor",
        "author",
    )

    actions = None
    list_display = (
        "__str__",
        "created_at",
        "rule",
        "rule_version",
        "actor",
        "author",
        "by_superuser_alone",
    )
    list_filter = ("by_superuser_alone", "created_at")
    list_select_related = ("actor", "author")


# The rule is the pk as text, but the model does not forbid other text: only a
# number of at most 18 digits is cast, so other text sorts by its text, after the
# numbers in ascending order and before them in descending order.
_RULE_NUMBER = Case(
    When(rule__regex=r"^[0-9]{1,18}$", then=Cast("rule", BigIntegerField())),
    default=None,
    output_field=BigIntegerField(),
)


class _RuleFilter(admin.SimpleListFilter):
    """Shows the versions of one rule only, the rules in the order of their numbers."""

    title = _("rule")
    parameter_name = "rule"

    def lookups(
        self, request: HttpRequest, model_admin: admin.ModelAdmin
    ) -> list[tuple[str, str]]:
        """Return each rule that has a version, by number."""
        rules = (
            model_admin.get_queryset(request)
            .order_by(_RULE_NUMBER, "rule")
            .values_list("rule", flat=True)
            .distinct()
        )
        return [(rule, rule) for rule in rules]

    def queryset(self, request: HttpRequest, queryset: QuerySet) -> QuerySet:
        """Keep the versions of the chosen rule."""
        if self.value() is None:
            return queryset
        return queryset.filter(rule=self.value())


@admin.register(RuleVersion)
class RuleVersionAdmin(_ReadOnlyAdmin):
    """Shows each text of a rule that was in force, with filters.

    The rule of a version is the pk of the rule as text, so the list sorts on
    its number: rule 2 comes before rule 10.
    """

    shown_fields = (
        "argument",
        "value",
        "kind",
        "rule",
        "author",
    )

    actions = None
    list_display = (
        "__str__",
        "created_at",
        "shown_rule",
        "number",
        *(
            f"shown_{name}" if name in _BOUNDS else name
            for name in RuleText.text_field_names()
        ),
        "author",
    )
    readonly_fields = tuple(f"shown_{name}" for name in _BOUNDS)
    list_filter = (_RuleFilter, "effect", "mode", ("kind", _KindFilter), "created_at")
    list_select_related = ("author", "kind")

    def get_form(
        self, request: HttpRequest, obj: RuleVersion | None = None, **kwargs: Any
    ) -> type[ModelForm]:
        """Name the time zone in the help text of each field of a day."""
        kwargs["help_texts"] = {
            **_day_help_texts(""),
            **{
                f"shown_{name}": RuleVersion._meta.get_field(name).help_text
                for name in _BOUNDS
            },
            **kwargs.get("help_texts", {}),
        }
        return super().get_form(request, obj, **kwargs)

    def get_fields(
        self, request: HttpRequest, obj: RuleVersion | None = None
    ) -> list[Any]:
        """Put the shown bounds where the stored bounds were."""
        return [
            f"shown_{name}" if name in _BOUNDS else name
            for name in super().get_fields(request, obj)
            if name not in self.readonly_fields
        ]

    def get_ordering(self, request: HttpRequest) -> list[Any]:
        """Sort by the number of the rule, then the number of the version."""
        return [_RULE_NUMBER, "rule", "number"]

    @admin.display(
        description=RuleVersion._meta.get_field("rule").verbose_name,
        ordering=_RULE_NUMBER,
    )
    def shown_rule(self, version: RuleVersion) -> str:
        """Show the rule of the version, sorted by number."""
        return version.rule


def _shown_bound(name: str) -> Callable[[RuleVersionAdmin, RuleVersion], object]:
    """Return the display of a bound of a version, with no zeros at the end."""
    field = RuleVersion._meta.get_field(name)

    @admin.display(description=field.verbose_name, ordering=name)
    def display(self: RuleVersionAdmin, version: RuleVersion) -> object:
        return _display_value(
            field, getattr(version, name), self.get_empty_value_display()
        )

    return display


for _name in _BOUNDS:
    setattr(RuleVersionAdmin, f"shown_{_name}", _shown_bound(_name))


@admin.register(RuleRemoval)
class RuleRemovalAdmin(_ReadOnlyAdmin):
    """Shows who removed each rule, with filters."""

    shown_fields = (
        "rule",
        "server_name",
        "tool_name",
        "person",
        "actor",
    )

    actions = None
    list_display = (
        "__str__",
        "created_at",
        "rule",
        "rule_version",
        "server_name",
        "tool_name",
        "person",
        "actor",
    )
    list_filter = ("created_at",)
    list_select_related = ("person", "actor")
