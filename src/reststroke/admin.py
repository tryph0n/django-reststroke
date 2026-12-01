import json
from typing import Any

from django import forms
from django.contrib import admin, messages
from django.contrib.admin import AdminSite
from django.contrib.admin.utils import unquote
from django.core.exceptions import PermissionDenied
from django.db import models
from django.db.models.fields.related import ForeignKey
from django.forms import ModelChoiceField, ModelForm
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import render
from django.template.response import TemplateResponse
from django.urls import URLPattern, path, reverse
from django.utils import formats, timezone
from django.utils.html import format_html
from django.utils.safestring import SafeString
from django.utils.translation import gettext_lazy as _
from django.views.decorators.debug import sensitive_variables

from reststroke.activations import (
    AUTHOR_CANNOT_ACTIVATE,
    NO_RIGHT_TO_WRITE_RULES,
    NOTHING_WAITS,
    TEXT_CHANGED,
    ActivationRefused,
    activate_rule,
)
from reststroke.agent_lists import one_change
from reststroke.arrivals import ABOVE_RIGHTS
from reststroke.decisions import (
    ALREADY_DECIDED,
    DEADLINE_PASSED,
    FINGERPRINT_MISMATCH,
    DecisionRefused,
    decide,
)
from reststroke.models import (
    Agent,
    AgentSession,
    AgentToolRight,
    AuditEntry,
    Call,
    CallRight,
    Decision,
    DecisionRight,
    OwnCallRight,
    Rule,
    RuleActivation,
    RuleRight,
    RuleVersion,
    Tool,
    ToolMarkEntry,
    ToolReview,
)
from reststroke.reviews import (
    DEFINITION_CHANGED,
    DEFINITION_UNKNOWN,
    NOT_TO_REVIEW,
    ReviewRefused,
    changes_since_review,
    definition_text,
    review_tool,
)
from reststroke.rights import (
    NO_RIGHT_TO_DECIDE,
    OWN_CALL_ABOVE_RIGHTS,
    OWN_CALL_RESERVED,
    can_write_rules,
    decision_refusal,
    rule_tools,
)
from reststroke.rules import (
    DAILY_BUDGET_USED_UP,
    REFUSED_BY_RULE,
    RULE_EVALUATION_FAILED,
    SENDS_DATA_OUT,
    TOOL_TO_REVIEW,
)
from reststroke.statuses import CallStatus
from reststroke.utils.reasons import reason_label


def _coded_label(code: str) -> SafeString | str:
    """Return the label of a stored code, with the code as its tooltip.

    The tooltip lets a developer find the code that the log and the gate show.
    A code with no label shows as itself, with no tooltip.
    """
    label = reason_label(code)
    if label == code:
        return code
    return format_html('<span title="{}">{}</span>', code, label)


@admin.register(DecisionRight)
class DecisionRightAdmin(admin.ModelAdmin):
    """Sets which groups decide the calls to which tools.

    The standard model permissions control who sets the rights.
    """

    fields = ("tool", "group")
    list_display = ("tool", "group", "created_at")
    list_filter = ("group", "tool")


@admin.register(CallRight)
class CallRightAdmin(admin.ModelAdmin):
    """Sets which groups make calls to which tools.

    The standard model permissions control who sets the rights.
    """

    fields = ("tool", "group")
    list_display = ("tool", "group", "created_at")
    list_filter = ("group", "tool")


class OneListChangeAdmin(admin.ModelAdmin):
    """Save the many-to-many fields of a page as one change of the agent lists.

    The form writes each field with ``set()``, which removes before it adds,
    and the fields one after the other, so a requester who moves from one
    entry of a list to another would lose their open calls at the removal
    (#267). ``one_change()`` checks the lists once, after the last field. The
    page of the agents uses it, and so can the page of the users of a host,
    which changes the groups of a person.
    """

    def save_related(
        self, request: HttpRequest, form: Any, formsets: Any, change: bool
    ) -> None:
        """Save the fields and the inlines, then refuse the calls outside the lists."""
        with one_change():
            super().save_related(request, form, formsets, change)


@admin.register(Agent)
class AgentAdmin(OneListChangeAdmin):
    """Adds the agents, disables them, makes their keys and sets their requesters.

    The page of a new key shows the key once: reststroke keeps only its hash,
    so no page shows it again. The standard model permissions control who does
    this; making a key needs the change permission. The lists of persons and
    groups are the requesters for whom the agent may act (#152): an agent with
    no list makes no call.
    """

    actions = None
    fields = ("name", "is_active", "requesters", "requester_groups", "key")
    filter_horizontal = ("requesters", "requester_groups")
    readonly_fields = ("key",)
    list_display = ("name", "is_active", "created_at")
    list_filter = ("is_active",)

    @admin.display(description=_("key"))
    def key(self, obj: Agent) -> SafeString | str:
        """Say whether the agent has a key, and link to the page of a new key."""
        if obj.pk is None:
            return _("Save the agent, then make its key here.")
        state = _("The agent has a key.") if obj.key_hash else _("No key yet.")
        url = reverse("admin:reststroke_agent_key", args=[obj.pk])
        return format_html('{} <a href="{}">{}</a>', state, url, _("Make a new key"))

    def get_urls(self) -> list[URLPattern]:
        """Put the page of a new key before the patterns of Django."""
        custom = path(
            "<path:object_id>/key/",
            self.admin_site.admin_view(self.key_view),
            name="reststroke_agent_key",
        )
        return [custom, *super().get_urls()]

    @sensitive_variables()
    def key_view(self, request: HttpRequest, object_id: str) -> HttpResponse:
        """Ask to confirm, and on a POST make a new key and show it once.

        The old key stops at once. The page is rendered here, so that an error
        report shows no local variable that holds the key, and the admin does
        not let a browser cache it.
        """
        agent = self.get_object(request, unquote(object_id))
        if agent is None:
            raise Http404
        if not self.has_change_permission(request, agent):
            raise PermissionDenied
        context = {
            **self.admin_site.each_context(request),
            "title": _("Make a new key"),
            "opts": self.opts,
            "original": agent,
            "agent": agent,
        }
        if request.method == "POST":
            key = agent.make_key()
            self.log_change(request, agent, [{"changed": {"fields": ["key"]}}])
            context["key"] = key
        return render(request, "admin/reststroke/agent/key.html", context)


@admin.register(AgentToolRight)
class AgentToolRightAdmin(admin.ModelAdmin):
    """Sets which agents have the right to call which tools.

    The standard model permissions control who sets the rights.
    """

    fields = ("agent", "tool")
    list_display = ("agent", "tool", "created_at")
    list_filter = ("agent", "tool")


@admin.register(OwnCallRight)
class OwnCallRightAdmin(admin.ModelAdmin):
    """Sets which groups decide their own calls, and so reserves them on a tool.

    A tool with at least one row reserves the decision of one's own call to
    these groups. The standard model permissions control who sets the rights.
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
    start_date = forms.DateField(required=False)
    end_date = forms.DateField(required=False)
    mode = forms.ChoiceField(choices=Rule.Mode.choices)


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
        is_author = rule.proposed_by_id == request.user.pk
        context = {
            **self.admin_site.each_context(request),
            "title": _("Activate a rule"),
            "opts": self.opts,
            "original": rule,
            "rule": rule,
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


_REVIEW_MESSAGES = {
    NO_RIGHT_TO_WRITE_RULES: _("You cannot write the rules on this tool."),
    NOT_TO_REVIEW: _("This tool does not wait for a review."),
    DEFINITION_UNKNOWN: _(
        "No stored tool list holds the definition of this tool: no list has "
        "reported it yet, or the last report of its server was refused (see the "
        "log of reststroke). It cannot be reviewed."
    ),
    DEFINITION_CHANGED: _(
        "The tool changed since the page showed it. Read it again before you review it."
    ),
}


@admin.register(Tool)
class ToolAdmin(admin.ModelAdmin):
    """Sets the mark "sends data out" and the declaration of the arguments.

    The model permissions are not enough: a person also needs the right to
    write rules on the tool, because removing the mark lets an "accept" rule
    apply. A broken declaration is refused with what breaks it
    (``Tool.clean()``), and a new declaration makes the tool to review (#187).
    No tool is added or deleted here, and each change of the mark is recorded
    with its actor. No bulk action.
    """

    actions = None
    fields = (
        "server",
        "name",
        "arguments",
        "sends_data_out",
        "created_at",
        "review",
    )
    readonly_fields = ("server", "name", "created_at", "review")
    list_display = ("server", "name", "sends_data_out", "to_review", "created_at")
    list_filter = ("sends_data_out", "server")

    @admin.display(description=_("to review"), boolean=True)
    def to_review(self, obj: Tool) -> bool:
        """Show whether no person reviewed the current definition."""
        return obj.to_review

    @admin.display(description=_("review"))
    def review(self, obj: Tool) -> SafeString | str:
        """Link to the review page when the tool is to review."""
        if not obj.to_review:
            return _("Reviewed")
        url = reverse("admin:reststroke_tool_review", args=[obj.pk])
        return format_html('<a href="{}">{}</a>', url, _("Review the tool"))

    def get_urls(self) -> list[URLPattern]:
        """Put the review page before the patterns of Django."""
        custom = path(
            "<path:object_id>/review/",
            self.admin_site.admin_view(self.review_view),
            name="reststroke_tool_review",
        )
        return [custom, *super().get_urls()]

    def review_view(self, request: HttpRequest, object_id: str) -> HttpResponse:
        """Show the full definition and its changes, and review it on a POST.

        The POST carries the fingerprint of the definition that the page
        showed. ``review_tool()`` refuses it when the tool changed since, and
        the person then sees the new definition.
        """
        tool = self.get_object(request, unquote(object_id))
        if tool is None:
            raise Http404
        if not self.has_change_permission(request, tool):
            raise PermissionDenied
        change_url = reverse("admin:reststroke_tool_change", args=[tool.pk])
        review_url = reverse("admin:reststroke_tool_review", args=[tool.pk])
        if request.method == "POST":
            try:
                review_tool(tool, request.user, request.POST.get("fingerprint", ""))
            except ReviewRefused as refused:
                self.message_user(
                    request, str(_REVIEW_MESSAGES[refused.reason_code]), messages.ERROR
                )
                if refused.reason_code == DEFINITION_CHANGED:
                    return HttpResponseRedirect(review_url)
            except Tool.DoesNotExist:
                raise Http404 from None
            else:
                self.message_user(
                    request, str(_("The tool is reviewed.")), messages.SUCCESS
                )
            return HttpResponseRedirect(change_url)
        if not tool.to_review:
            self.message_user(
                request, str(_REVIEW_MESSAGES[NOT_TO_REVIEW]), messages.ERROR
            )
            return HttpResponseRedirect(change_url)
        context = {
            **self.admin_site.each_context(request),
            "title": _("Review a tool"),
            "opts": self.opts,
            "original": tool,
            "tool": tool,
            "definition_text": definition_text(tool.definition_view()),
            "changes": changes_since_review(tool),
            "known": bool(tool.definition),
            "fingerprint": tool.definition_fingerprint(),
            "change_url": change_url,
        }
        return TemplateResponse(request, "admin/reststroke/tool/review.html", context)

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


_DECISION_MESSAGES = {
    NO_RIGHT_TO_DECIDE: _("You cannot decide the calls to the tool of this call."),
    OWN_CALL_RESERVED: _(
        "The tool of this call reserves the decision of one's own call: "
        "another person must decide it."
    ),
    OWN_CALL_ABOVE_RIGHTS: _(
        "This call arrived above the rights of its requester: "
        "another person must decide it."
    ),
    ALREADY_DECIDED: _("This call does not wait for a decision any more."),
    FINGERPRINT_MISMATCH: _(
        "This call changed since it arrived: it cannot be accepted, only refused. "
        "Read it again before you refuse it."
    ),
    DEADLINE_PASSED: _(
        "The deadline of this call has passed: it cannot be accepted, only refused."
    ),
}
_NO_FINGERPRINT_MESSAGE = _(
    "The decision came without the fingerprint of the call. Open the call "
    "again, then accept it or refuse it."
)
_DECISION_DONE = {
    Decision.Outcome.ACCEPTED: _("The call is accepted."),
    Decision.Outcome.REFUSED: _("The call is refused."),
}


_NO_RULE_TEXT = _("No rule decides this call, so a person decides.")
_ASKED_TEXT = _("Rule %(rule)s asks a person to decide.")
_WAIT_TEXTS = {
    RULE_EVALUATION_FAILED: _(
        "Rule %(rule)s could not compare its argument, so a person decides."
    ),
    SENDS_DATA_OUT: _(
        "Rule %(rule)s accepts this call, but its tool sends data out, "
        "so a person decides."
    ),
    DAILY_BUDGET_USED_UP: _(
        "Rule %(rule)s accepts this call, but its daily budget is used up, "
        "so a person decides."
    ),
    TOOL_TO_REVIEW: _(
        "Rule %(rule)s accepts this call, but no person reviewed the current "
        "definition of its tool, so a person decides."
    ),
    FINGERPRINT_MISMATCH: _(
        "The call changed after it was accepted, so it waits again."
    ),
    ABOVE_RIGHTS: _(
        "Rule %(rule)s accepts this call, but the requester has no right to "
        "make calls to this tool, so a person decides."
    ),
}


def _rule_url(request: HttpRequest, admin_site: AdminSite, citation: str) -> str:
    """Return the URL of the rule that a decision or an entry cites, or "".

    The citation is the pk of the rule as text. There is no URL when the rule
    is gone (a writer deleted it) or when the person may not view it: the page
    never links to a page that the person cannot open.
    """
    if not (citation.isascii() and citation.isdecimal()):
        return ""
    rule = Rule.objects.filter(pk=int(citation)).first()
    if rule is None or not admin_site._registry[Rule].has_view_permission(
        request, rule
    ):
        return ""
    return reverse("admin:reststroke_rule_change", args=[rule.pk])


def _waiting_entry(call: Call) -> AuditEntry | None:
    """Return the last entry that made the call wait, or None.

    It is its arrival, or a forward that sent it back to pending.
    """
    return (
        call.audit_entries.filter(new_status=CallStatus.PENDING)
        .exclude(old_status=CallStatus.PENDING)
        .last()
    )


def _why_it_waits(entry: AuditEntry | None) -> str:
    """Return the plain text that says why the call waits, or "" if no entry says it.

    A code with no text shows the code.
    """
    if entry is None:
        return ""
    if not entry.reason_code:
        text = _ASKED_TEXT if entry.rule else _NO_RULE_TEXT
    elif entry.reason_code in _WAIT_TEXTS:
        text = _WAIT_TEXTS[entry.reason_code]
    else:
        return entry.reason_code
    return str(text) % {"rule": entry.rule}


def _deadline_text(call: Call) -> str:
    """Return the deadline in the current time zone and the active language."""
    if call.deadline is None:
        return ""
    return formats.date_format(timezone.localtime(call.deadline), "DATETIME_FORMAT")


def _fingerprint_rows(call: Call) -> list[tuple[str, str]]:
    """Return the label and the text of each field that the fingerprint covers.

    The arguments are not in the rows: the page shows them as indented JSON.
    """
    values = (
        ("server_name", call.server_name),
        ("tool_name", call.tool_name),
        ("requester", call.requester.get_username()),
        ("requester_message", call.requester_message),
        ("justification", call.justification),
        ("evidence", call.evidence),
        ("deadline", _deadline_text(call)),
    )
    return [(Call._meta.get_field(name).verbose_name, text) for name, text in values]


def _identity_rows(call: Call) -> list[tuple[str, str]]:
    """Return the label and the text that name the call on a decision page.

    The fingerprint does not cover them: they tell two calls apart.
    """
    return [
        (_("number"), str(call.pk)),
        (Call._meta.get_field("agent").verbose_name, call.agent.name),
        (Call._meta.get_field("session").verbose_name, call.session.reference),
        (Call._meta.get_field("origin_reference").verbose_name, call.origin_reference),
    ]


class DecisionInline(admin.TabularInline):
    """Shows the decisions on the page of a call.

    The inline is read-only because the call admin has no change permission.
    It follows the view permission of the call, so a person who reads a call
    reads its decisions.
    """

    model = Decision
    fields = (
        "outcome",
        "rule",
        "rule_version",
        "decided_by",
        "decided_at",
        "shown_reason",
    )
    readonly_fields = ("rule_version", "shown_reason")

    @admin.display(description=Decision._meta.get_field("reason").verbose_name)
    def shown_reason(self, decision: Decision) -> SafeString | str:
        """Return the label of the stored code of a refusal by a rule.

        The text that a person typed shows as written: it is their own words.
        """
        if decision.reason == REFUSED_BY_RULE:
            return _coded_label(decision.reason)
        return decision.reason

    def _cited_rule(self, request: HttpRequest) -> Any:
        """Return the read-only column that links the cited rule, once per request."""

        def cited_rule(decision: Decision) -> SafeString | str:
            url = _rule_url(request, self.admin_site, decision.rule)
            if url:
                return format_html('<a href="{}">{}</a>', url, decision.rule)
            return decision.rule

        if not hasattr(request, "_reststroke_cited_rule"):
            label = Decision._meta.get_field("rule").verbose_name
            cited_rule.short_description = label  # type: ignore[attr-defined]
            request._reststroke_cited_rule = cited_rule  # type: ignore[attr-defined]
        return request._reststroke_cited_rule  # type: ignore[attr-defined]

    def get_fields(
        self, request: HttpRequest, obj: models.Model | None = None
    ) -> list[Any]:
        """Put the link of the cited rule where the text of the rule was."""
        column = self._cited_rule(request)
        return [column if name == "rule" else name for name in self.fields]

    def get_readonly_fields(
        self, request: HttpRequest, obj: models.Model | None = None
    ) -> list[Any]:
        """Declare the link of the cited rule as read-only."""
        return [*super().get_readonly_fields(request, obj), self._cited_rule(request)]

    def has_view_permission(
        self, request: HttpRequest, obj: models.Model | None = None
    ) -> bool:
        """Allow the decisions to a person who may view the calls."""
        return request.user.has_perm("reststroke.view_call")


class AuditEntryInline(admin.TabularInline):
    """Shows the audit entries on the page of a call, with their reasons readable.

    Nobody adds, changes or deletes an entry. A person who may view the audit
    entries reads them here.
    """

    model = AuditEntry
    fields = (
        "created_at",
        "actor",
        "rule",
        "rule_version",
        "old_status",
        "new_status",
        "shown_reason_code",
    )
    readonly_fields = fields

    @admin.display(description=AuditEntry._meta.get_field("reason_code").verbose_name)
    def shown_reason_code(self, entry: AuditEntry) -> SafeString | str:
        """Return the label of the stored code of the entry."""
        return _coded_label(entry.reason_code)

    def has_add_permission(
        self, request: HttpRequest, obj: models.Model | None = None
    ) -> bool:
        """Refuse the addition: the services of reststroke write the entries."""
        return False

    def has_change_permission(
        self, request: HttpRequest, obj: models.Model | None = None
    ) -> bool:
        """Refuse the change: an entry is never changed."""
        return False

    def has_delete_permission(
        self, request: HttpRequest, obj: models.Model | None = None
    ) -> bool:
        """Refuse the deletion: an entry is never deleted."""
        return False

    def has_view_permission(
        self, request: HttpRequest, obj: models.Model | None = None
    ) -> bool:
        """Show the entries to a person who may view the audit entries."""
        return request.user.has_perm("reststroke.view_auditentry")


@admin.register(Call)
class CallAdmin(_ReadOnlyAdmin):
    """Shows the calls.

    Only the decision buttons change a call. The names of the tool are copied
    on the call, so a call whose tool is removed stays readable.
    """

    inlines = (DecisionInline, AuditEntryInline)

    list_display = (
        "__str__",
        "agent",
        "requester",
        "status",
        "created_at",
    )
    list_filter = ("status", "agent")
    search_fields = ("tool_name", "server_name")

    def get_urls(self) -> list[URLPattern]:
        """Put the decision pages before the patterns of Django.

        The outcome comes from the URL, never from the form. Both pages go
        through the access control of the admin.
        """
        custom = [
            path(
                "<path:object_id>/accept/",
                self.admin_site.admin_view(self.decide_view),
                {"outcome": Decision.Outcome.ACCEPTED},
                name="reststroke_call_accept",
            ),
            path(
                "<path:object_id>/refuse/",
                self.admin_site.admin_view(self.decide_view),
                {"outcome": Decision.Outcome.REFUSED},
                name="reststroke_call_refuse",
            ),
        ]
        return [*custom, *super().get_urls()]

    def render_change_form(
        self,
        request: HttpRequest,
        context: dict[str, Any],
        add: bool = False,
        change: bool = False,
        form_url: str = "",
        obj: Call | None = None,
    ) -> HttpResponse:
        """Give the page the two decision links of a call that waits.

        A person who cannot decide the calls to the tool gets no link. A call
        whose deadline has passed gets only the refusal link (#183).
        """
        if (
            obj is not None
            and obj.status == CallStatus.PENDING
            and decision_refusal(request.user, obj) is None
        ):
            if not obj.deadline_passed():
                context["accept_url"] = reverse(
                    "admin:reststroke_call_accept", args=[obj.pk]
                )
            context["refuse_url"] = reverse(
                "admin:reststroke_call_refuse", args=[obj.pk]
            )
        return super().render_change_form(request, context, add, change, form_url, obj)

    def decide_view(
        self, request: HttpRequest, object_id: str, outcome: str
    ) -> HttpResponse:
        """Show the call that waits, and decide it on a POST.

        The decision concerns the call of the URL only. The POST carries the
        fingerprint of what the page showed, and always goes through
        ``decide()``, which checks the right, the status and the fingerprint
        and audits a refusal. The view catches the refusal and redirects, so
        that a request inside a transaction keeps the audit entry.
        """
        call = self.get_object(request, unquote(object_id))
        if call is None:
            raise Http404
        if not self.has_view_permission(request, call):
            raise PermissionDenied
        change_url = reverse("admin:reststroke_call_change", args=[call.pk])
        refuse_url = reverse("admin:reststroke_call_refuse", args=[call.pk])
        if request.method == "POST":
            reason = ""
            if outcome == Decision.Outcome.REFUSED:
                reason = request.POST.get("reason", "")
            try:
                decide(
                    call,
                    request.user,
                    outcome,
                    reason,
                    fingerprint=request.POST.get("fingerprint", ""),
                )
            except DecisionRefused as refused:
                if (
                    refused.reason_code == FINGERPRINT_MISMATCH
                    and not request.POST.get("fingerprint")
                    and call.fingerprint == call.compute_fingerprint()
                ):
                    self.message_user(
                        request, str(_NO_FINGERPRINT_MESSAGE), messages.ERROR
                    )
                    return HttpResponseRedirect(change_url)
                self.message_user(
                    request,
                    str(_DECISION_MESSAGES[refused.reason_code]),
                    messages.ERROR,
                )
                if refused.reason_code == FINGERPRINT_MISMATCH:
                    return HttpResponseRedirect(refuse_url)
            else:
                self.message_user(
                    request, str(_DECISION_DONE[outcome]), messages.SUCCESS
                )
            return HttpResponseRedirect(change_url)
        if decision_refusal(request.user, call) is not None:
            raise PermissionDenied
        if call.status != CallStatus.PENDING:
            self.message_user(
                request, str(_DECISION_MESSAGES[ALREADY_DECIDED]), messages.ERROR
            )
            return HttpResponseRedirect(change_url)
        accepting = outcome == Decision.Outcome.ACCEPTED
        fingerprint = call.compute_fingerprint()
        if accepting and call.fingerprint != fingerprint:
            self.message_user(
                request, str(_DECISION_MESSAGES[FINGERPRINT_MISMATCH]), messages.ERROR
            )
            return HttpResponseRedirect(refuse_url)
        if accepting and call.deadline_passed():
            self.message_user(
                request, str(_DECISION_MESSAGES[DEADLINE_PASSED]), messages.ERROR
            )
            return HttpResponseRedirect(change_url)
        entry = _waiting_entry(call)
        context = {
            **self.admin_site.each_context(request),
            "title": _("Accept a call") if accepting else _("Refuse a call"),
            "submit_label": (
                _("Accept this call") if accepting else _("Refuse this call")
            ),
            "opts": self.opts,
            "original": call,
            "accepting": accepting,
            "identity_rows": _identity_rows(call),
            "rows": _fingerprint_rows(call),
            "change_url": change_url,
            "arguments": json.dumps(
                call.arguments, ensure_ascii=False, indent=2, sort_keys=True
            ),
            "fingerprint": fingerprint,
            "why_it_waits": _why_it_waits(entry),
            "rule_url": _rule_url(
                request, self.admin_site, entry.rule if entry else ""
            ),
            "rule_citation": entry.rule if entry else "",
        }
        return TemplateResponse(request, "admin/reststroke/call/decide.html", context)


class ReasonCodeFilter(admin.SimpleListFilter):
    """Filters the audit entries on the stored reason code, shown by its label."""

    title = AuditEntry._meta.get_field("reason_code").verbose_name
    parameter_name = "reason_code"

    def lookups(
        self, request: HttpRequest, model_admin: admin.ModelAdmin
    ) -> list[tuple[str, str]]:
        """List the codes that the entries hold, ordered by label."""
        codes = (
            AuditEntry.objects.exclude(reason_code="")
            .order_by()
            .values_list("reason_code", flat=True)
            .distinct()
        )
        return sorted(
            ((code, reason_label(code)) for code in codes), key=lambda x: x[1]
        )

    def queryset(
        self, request: HttpRequest, queryset: models.QuerySet
    ) -> models.QuerySet:
        """Keep the entries that store the chosen code."""
        if self.value() is None:
            return queryset
        return queryset.filter(reason_code=self.value())


@admin.register(AuditEntry)
class AuditEntryAdmin(_ReadOnlyAdmin):
    """Shows the audit entries, with filters. Nobody changes or deletes one."""

    actions = None
    list_display = (
        "__str__",
        "created_at",
        "call",
        "actor",
        "rule",
        "rule_version",
        "old_status",
        "new_status",
        "shown_reason_code",
    )
    list_filter = ("new_status", ReasonCodeFilter, "created_at")
    list_select_related = ("call", "actor")
    exclude = ("reason_code",)
    readonly_fields = ("shown_reason_code",)

    @admin.display(
        description=AuditEntry._meta.get_field("reason_code").verbose_name,
        ordering="reason_code",
    )
    def shown_reason_code(self, entry: AuditEntry) -> SafeString | str:
        """Return the label of the stored code of the entry."""
        return _coded_label(entry.reason_code)


@admin.register(ToolMarkEntry)
class ToolMarkEntryAdmin(_ReadOnlyAdmin):
    """Shows who set or removed the mark "sends data out", with filters."""

    actions = None
    list_display = (
        "__str__",
        "created_at",
        "server_name",
        "tool_name",
        "actor",
        "sends_data_out",
    )
    list_filter = ("sends_data_out", "server_name", "created_at")
    list_select_related = ("actor",)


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


@admin.register(ToolReview)
class ToolReviewAdmin(_ReadOnlyAdmin):
    """Shows who reviewed which definition of which tool, with filters.

    The definition that the person saw shows each hidden character as an
    escape, as on the review page.
    """

    actions = None
    list_display = ("__str__", "created_at", "server_name", "tool_name", "actor")
    list_filter = ("server_name", "created_at")
    list_select_related = ("actor",)
    exclude = ("seen",)
    readonly_fields = ("shown_seen",)

    @admin.display(description=ToolReview._meta.get_field("seen").verbose_name)
    def shown_seen(self, record: ToolReview) -> SafeString:
        """Return the definition that the person saw, as on the review page."""
        return format_html(
            '<pre style="white-space: pre-wrap; overflow-wrap: anywhere;">{}</pre>',
            definition_text(record.seen),
        )
