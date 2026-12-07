from datetime import date
from typing import Any

from django import forms
from django.contrib import admin, messages
from django.contrib.admin.utils import unquote
from django.core.exceptions import PermissionDenied
from django.db.models.fields.related import ForeignKey
from django.forms import ModelChoiceField, ModelForm
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import URLPattern, path, reverse
from django.utils.html import format_html
from django.utils.safestring import SafeString
from django.utils.translation import gettext_lazy as _

from reststroke.admin.base import _ReadOnlyAdmin
from reststroke.models import (
    Rule,
    RuleActivation,
    RuleText,
    RuleVersion,
)
from reststroke.rights import (
    can_write_rules,
    rule_tools,
)
from reststroke.rules.activations import (
    AUTHOR_CANNOT_ACTIVATE,
    NO_RIGHT_TO_WRITE_RULES,
    NOTHING_WAITS,
    TEXT_CHANGED,
    ActivationRefused,
    activate_rule,
)

_ACTIVATION_MESSAGES = {
    NO_RIGHT_TO_WRITE_RULES: _("You cannot write the rules on the tool of this rule."),
    NOTHING_WAITS: _("No text waits for activation on this rule."),
    AUTHOR_CANNOT_ACTIVATE: _("You wrote this text: a second person must activate it."),
    TEXT_CHANGED: _("The waiting text changed. Read it again before you activate it."),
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


def _activation_rows(rule: Rule) -> list[dict[str, Any]]:
    """Return a row for each field of the text: label, both texts, hidden value."""
    rows = []
    for name in RuleText.text_field_names():
        field = RuleText._meta.get_field(name)
        waiting = getattr(rule, f"proposed_{name}")
        shown = []
        for value in (getattr(rule, name), waiting):
            if field.choices and value:
                value = dict(field.flatchoices).get(value, value)
            shown.append("" if value is None else value)
        if isinstance(waiting, date):
            waiting = waiting.isoformat()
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


_IN_FORCE_FIELDS = (
    "version",
    "effect",
    "argument",
    "value",
    "daily_budget",
    "start_date",
    "end_date",
    "mode",
)
_PROPOSED_FIELDS = (
    "proposed_effect",
    "proposed_argument",
    "proposed_value",
    "proposed_daily_budget",
    "proposed_start_date",
    "proposed_end_date",
    "proposed_mode",
)


@admin.register(Rule)
class RuleAdmin(admin.ModelAdmin):
    """Sets the rules on the tools.

    The model permissions are not enough: a person also needs a right to write
    rules on the tool of the rule. No bulk action, so each delete checks its tool.
    The form writes only the waiting text of a rule; the text in force changes
    by activation.
    """

    actions = None
    list_display = (
        "tool",
        "state",
        "effect",
        "argument",
        "value",
        "daily_budget",
        "start_date",
        "end_date",
        "mode",
        "created_at",
    )
    list_filter = ("effect", "mode", "tool")

    @admin.display(description=_("state"))
    def state(self, obj: Rule) -> str:
        """Show the state of the rule under a translated column label."""
        return obj.state

    def get_fields(self, request: HttpRequest, obj: Rule | None = None) -> list[str]:
        """Show the waiting text; on a change, also the text in force."""
        if obj is None:
            return ["tool", *_PROPOSED_FIELDS]
        return [
            "tool",
            *_IN_FORCE_FIELDS,
            *_PROPOSED_FIELDS,
            "proposed_by",
            "activation",
        ]

    def get_readonly_fields(
        self, request: HttpRequest, obj: Rule | None = None
    ) -> list[str]:
        """Keep the tool and the text in force out of the change form."""
        if obj is None:
            return []
        return ["tool", *_IN_FORCE_FIELDS, "proposed_by", "activation"]

    @admin.display(description=_("activation"))
    def activation(self, obj: Rule) -> SafeString | str:
        """Link to the activation page when a text waits."""
        if obj.proposed_by_id is None:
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
                self.message_user(
                    request, str(_("The rule is active.")), messages.SUCCESS
                )
            return HttpResponseRedirect(change_url)
        if rule.proposed_by_id is None:
            self.message_user(
                request, str(_ACTIVATION_MESSAGES[NOTHING_WAITS]), messages.ERROR
            )
            return HttpResponseRedirect(change_url)
        is_author = rule.proposed_by_id == request.user.pk
        context = {
            **self.admin_site.each_context(request),
            "title": _("Activate a rule"),
            "opts": self.opts,
            "original": rule,
            "rule": rule,
            "rows": _activation_rows(rule),
            "author": rule.proposed_by,
            "alone": is_author and request.user.is_superuser,
            "second_person_needed": is_author and not request.user.is_superuser,
        }
        return TemplateResponse(request, "admin/reststroke/rule/activate.html", context)

    def save_model(
        self, request: HttpRequest, obj: Rule, form: ModelForm, change: bool
    ) -> None:
        """Save the waiting text and its author, never the text in force.

        A change saves only the waiting fields, so an activation that commits
        between the read and the save is not overwritten. A change that alters
        no waiting field saves nothing and keeps the author.
        """
        if not change:
            obj.proposed_by = request.user
            super().save_model(request, obj, form, change)
        elif any(name in form.changed_data for name in _PROPOSED_FIELDS):
            obj.proposed_by = request.user
            obj.save(update_fields=[*_PROPOSED_FIELDS, "proposed_by"])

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
        deletion can let an "accept" rule apply to calls that it stopped.
        """
        if not super().has_delete_permission(request, obj):
            return False
        if obj is None:
            return True
        if obj.effect in (Rule.Effect.REFUSE, Rule.Effect.ASK) and (
            not request.user.is_superuser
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


@admin.register(RuleActivation)
class RuleActivationAdmin(_ReadOnlyAdmin):
    """Shows who activated each rule text, with filters."""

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


@admin.register(RuleVersion)
class RuleVersionAdmin(_ReadOnlyAdmin):
    """Shows each text of a rule that was in force, with filters."""

    actions = None
    list_display = (
        "__str__",
        "created_at",
        "rule",
        "number",
        "effect",
        "argument",
        "value",
        "daily_budget",
        "start_date",
        "end_date",
        "mode",
        "author",
    )
    list_filter = ("effect", "mode", "created_at")
    list_select_related = ("author",)
