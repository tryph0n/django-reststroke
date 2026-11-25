from django import forms
from django.contrib import admin, messages
from django.contrib.admin.utils import unquote
from django.core.exceptions import PermissionDenied
from django.db import models
from django.db.models.fields.related import ForeignKey
from django.forms import ModelChoiceField, ModelForm
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import URLPattern, path, reverse
from django.utils.html import format_html
from django.utils.safestring import SafeString
from django.utils.translation import gettext_lazy as _

from reststroke.activations import (
    AUTHOR_CANNOT_ACTIVATE,
    NO_RIGHT_TO_WRITE_RULES,
    NOTHING_WAITS,
    TEXT_CHANGED,
    ActivationRefused,
    activate_rule,
)
from reststroke.models import (
    AgentSession,
    Call,
    Decision,
    DecisionRight,
    Rule,
    RuleRight,
    Tool,
    ToolMarkEntry,
)
from reststroke.rights import can_write_rules, rule_tools


@admin.register(DecisionRight)
class DecisionRightAdmin(admin.ModelAdmin):
    """Sets which groups decide the calls to which tools.

    The standard model permissions control who sets the rights.
    """

    fields = ("tool", "group")
    list_display = ("tool", "group", "created_at")
    list_filter = ("group", "tool")


@admin.register(RuleRight)
class RuleRightAdmin(admin.ModelAdmin):
    """Sets which groups write the rules on which tools.

    The standard model permissions control who sets the rights.
    """

    fields = ("tool", "group")
    list_display = ("tool", "group", "created_at")
    list_filter = ("group", "tool")


_ACTIVATION_MESSAGES = {
    NO_RIGHT_TO_WRITE_RULES: _("You cannot write the rules on the tool of this rule."),
    NOTHING_WAITS: _("No text waits for activation on this rule."),
    AUTHOR_CANNOT_ACTIVATE: _("You wrote this text: a second person must activate it."),
    TEXT_CHANGED: _("The waiting text changed. Read it again before you activate it."),
}


class _ActivationForm(forms.Form):
    """The waiting text that the activation page showed, sent back."""

    effect = forms.CharField(strip=False)
    argument = forms.CharField(strip=False, required=False)
    value = forms.CharField(strip=False, required=False)
    daily_budget = forms.IntegerField(min_value=0, required=False)


_IN_FORCE_FIELDS = ("effect", "argument", "value", "daily_budget")
_PROPOSED_FIELDS = (
    "proposed_effect",
    "proposed_argument",
    "proposed_value",
    "proposed_daily_budget",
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
        "created_at",
    )
    list_filter = ("effect", "tool")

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
                activate_rule(rule, request.user, **form.cleaned_data)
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
        context = {
            **self.admin_site.each_context(request),
            "title": _("Activate a rule"),
            "opts": self.opts,
            "original": rule,
            "rule": rule,
            "author": rule.proposed_by,
            "alone": rule.proposed_by_id == request.user.pk,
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


@admin.register(Tool)
class ToolAdmin(admin.ModelAdmin):
    """Sets and removes the mark "sends data out" on the tools.

    The model permissions are not enough: a person also needs the right to
    write rules on the tool, because removing the mark lets an "accept" rule
    apply. Only the mark changes; no tool is added or deleted here, and each
    change of the mark is recorded with its actor. No bulk action.
    """

    actions = None
    fields = ("server", "name", "arguments", "sends_data_out", "created_at")
    readonly_fields = ("server", "name", "arguments", "created_at")
    list_display = ("server", "name", "sends_data_out", "created_at")
    list_filter = ("sends_data_out", "server")

    def has_add_permission(self, request: HttpRequest) -> bool:
        """Refuse every addition: the tools come by another way."""
        return False

    def has_delete_permission(
        self, request: HttpRequest, obj: Tool | None = None
    ) -> bool:
        """Refuse every deletion: the tools go by another way."""
        return False

    def has_change_permission(
        self, request: HttpRequest, obj: Tool | None = None
    ) -> bool:
        """Allow a change to a person with the right on the tool."""
        return super().has_change_permission(request, obj) and (
            obj is None or can_write_rules(request.user, obj)
        )

    def save_model(
        self, request: HttpRequest, obj: Tool, form: ModelForm, change: bool
    ) -> None:
        """Save the tool and record the actor when the mark changes."""
        super().save_model(request, obj, form, change)
        if "sends_data_out" in form.changed_data:
            ToolMarkEntry.objects.create(
                tool=obj,
                server_name=obj.server,
                tool_name=obj.name,
                actor=request.user,
                sends_data_out=obj.sends_data_out,
            )


class _ReadOnlyAdmin(admin.ModelAdmin):
    """Shows rows that only the services of reststroke write.

    A change, an addition or a deletion by hand would skip the decision
    services (rights, audit), so nobody gets them, superusers included. The
    view permission still lets a person read the rows.
    """

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(
        self, request: HttpRequest, obj: models.Model | None = None
    ) -> bool:
        return False

    def has_delete_permission(
        self, request: HttpRequest, obj: models.Model | None = None
    ) -> bool:
        return False


@admin.register(AgentSession)
class AgentSessionAdmin(_ReadOnlyAdmin):
    """Shows the sessions that the gates name."""

    list_display = ("__str__", "agent", "reference", "created_at")
    list_filter = ("agent",)
    search_fields = ("reference",)


class DecisionInline(admin.TabularInline):
    """Shows the decisions on the page of a call.

    The inline is read-only because the call admin has no change permission.
    It follows the view permission of the call, so a person who reads a call
    reads its decisions.
    """

    model = Decision
    fields = ("outcome", "rule", "decided_by", "decided_at", "reason")

    def has_view_permission(
        self, request: HttpRequest, obj: models.Model | None = None
    ) -> bool:
        """Allow the decisions to a person who may view the calls."""
        return request.user.has_perm("reststroke.view_call")


@admin.register(Call)
class CallAdmin(_ReadOnlyAdmin):
    """Shows the calls.

    Only the decision buttons change a call. The names of the tool are copied
    on the call, so a call whose tool is removed stays readable.
    """

    inlines = (DecisionInline,)

    list_display = (
        "__str__",
        "agent",
        "requester",
        "status",
        "created_at",
    )
    list_filter = ("status", "agent")
    search_fields = ("tool_name", "server_name")
