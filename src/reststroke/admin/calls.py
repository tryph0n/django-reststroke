import json
import uuid
from contextlib import suppress
from typing import Any

from django.contrib import admin, messages
from django.contrib.admin import AdminSite
from django.contrib.admin.options import IncorrectLookupParameters
from django.contrib.admin.utils import unquote
from django.contrib.admin.views.main import ChangeList
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import models
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import URLPattern, path, reverse
from django.utils.decorators import method_decorator
from django.utils.html import format_html
from django.utils.safestring import SafeString
from django.utils.translation import gettext_lazy as _
from django.views.decorators.debug import sensitive_post_parameters

from reststroke.admin.base import (
    ShownStatusesMixin,
    _coded_label,
    _KindFilter,
    _ReadOnlyAdmin,
)
from reststroke.admin.shown import ShownNamesInline
from reststroke.calls.decisions import (
    ALREADY_DECIDED,
    FINGERPRINT_MISMATCH,
    VALUE_NOT_COPIED,
    DecisionRefused,
    InvalidReason,
    acceptance_blocker,
    decide,
)
from reststroke.models import (
    AuditEntry,
    Call,
    Decision,
    Rule,
    RuleVersion,
)
from reststroke.pages.call_page import call_context
from reststroke.pages.copy_field import (
    CHECK_COPY,
    COPY_FIELD,
    CopyField,
    copy_field_now,
    top_line,
)
from reststroke.pages.decision_messages import (
    DECISION_MESSAGES,
    NO_FINGERPRINT_MESSAGE,
    add_message_once,
    already_done,
    click_message,
    done_text,
    fingerprint_was_missing,
    personal_rule_message,
    refused_too_late,
    rule_of_first_click,
)
from reststroke.pages.decision_view import (
    SHOW_NEW_CONTENT,
    approval_state,
    approvals_text,
    level_text,
    requirements_level_text,
)
from reststroke.pages.reason_form import ReasonForm, reason_form
from reststroke.pages.reasons import EMPTIED_TEXT, is_rule_reason, person_reason
from reststroke.pages.refresh import refresh_answer, state_url
from reststroke.pages.rule_link import rule_url
from reststroke.pages.sign_in_bound import (
    refused_for_sign_in,
    sign_in_allowed_for_page,
    sign_in_refused,
)
from reststroke.rights import (
    decision_refusal,
    may_view_calls,
)
from reststroke.rules.in_force import requirements_now, stored_source
from reststroke.statuses import CallStatus
from reststroke.utils.characters import show_hidden, show_lines


def _call_page(number: int) -> str:
    """Return the page of a call in the admin, for the facts that cite a call."""
    return reverse("admin:reststroke_call_change", args=[number])


def _version_url(
    request: HttpRequest, admin_site: AdminSite, citation: str, number: int
) -> str:
    """Return the URL of the rule version that a decision or an entry cites, or "".

    The citation is the pk of the rule as text. There is no URL when the version
    is gone (the purge removed it) or when the person may not view rule
    versions: reading earlier texts of a rule is a right of its own.
    """
    if not admin_site.get_model_admin(RuleVersion).has_view_permission(request):
        return ""
    version = RuleVersion.objects.filter(rule=citation, number=number).first()
    if version is None:
        return ""
    return reverse("admin:reststroke_ruleversion_change", args=[version.pk])


def _cited_version(request: HttpRequest, admin_site: AdminSite) -> Any:
    """Return the read-only column of the cited rule version, once per request.

    The column serves the decisions and the audit entries of a call: both cite
    ``rule`` and ``rule_version``. It links the text of the version when the
    person may view rule versions, and shows the number alone otherwise.
    """
    if hasattr(request, "_reststroke_cited_version"):
        return request._reststroke_cited_version  # type: ignore[attr-defined]
    urls: dict[tuple[str, int], str] = {}

    def cited_version(row: Decision | AuditEntry) -> SafeString | str:
        number = row.rule_version
        if number is None:
            return admin_site.empty_value_display
        key = (row.rule, number)
        if key not in urls:
            urls[key] = _version_url(request, admin_site, *key)
        if urls[key]:
            return format_html('<a href="{}">{}</a>', urls[key], number)
        return str(number)

    cited_version.short_description = (  # type: ignore[attr-defined]
        Decision._meta.get_field("rule_version").verbose_name
    )
    request._reststroke_cited_version = cited_version  # type: ignore[attr-defined]
    return cited_version


class DecisionInline(ShownNamesInline):
    """Shows the decisions on the page of a call.

    The inline is read-only because the call admin has no change permission.
    It follows the view rule of the call admin (``may_view_calls()``: the
    permission ``view_call`` or ``change_call``), so a person who reads a call
    reads its decisions.
    """

    shown_fields = ("decided_by",)

    model = Decision
    fields = (
        "outcome",
        "rule",
        "rule_version",
        "decided_by",
        "decided_at",
        "shown_reason",
    )
    readonly_fields = ("outcome", "decided_by", "decided_at", "shown_reason")

    @admin.display(description=Decision._meta.get_field("reason").verbose_name)
    def shown_reason(self, decision: Decision) -> SafeString | str:
        """Return the label of the code of a rule, or the reason of a person.

        The details of a person show with each hidden character as an escape,
        like the other stored texts of the page (``person_reason()``).
        """
        if is_rule_reason(decision):
            return _coded_label(decision.reason)
        return person_reason(decision, decision.call.content_emptied_at is not None)

    def _cited_rule(self, request: HttpRequest) -> Any:
        """Return the read-only column that links the cited rule, once per request."""

        def cited_rule(decision: Decision) -> SafeString | str:
            url = rule_url(request, decision.rule)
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
        """Put the links of the cited rule and its version where their numbers were."""
        columns = {
            "rule": self._cited_rule(request),
            "rule_version": _cited_version(request, self.admin_site),
        }
        return [columns.get(name, name) for name in self.fields]

    def get_readonly_fields(
        self, request: HttpRequest, obj: models.Model | None = None
    ) -> list[Any]:
        """Declare the links of the cited rule and its version as read-only."""
        return [
            *super().get_readonly_fields(request, obj),
            self._cited_rule(request),
            _cited_version(request, self.admin_site),
        ]

    def get_queryset(self, request: HttpRequest) -> models.QuerySet:
        """Load the person who decided and the call with each decision: one query."""
        return super().get_queryset(request).select_related("decided_by", "call")

    def has_view_permission(
        self, request: HttpRequest, obj: models.Model | None = None
    ) -> bool:
        """Allow the decisions to a person who may view the calls."""
        return may_view_calls(request.user)


class AuditEntryInline(ShownStatusesMixin, ShownNamesInline):
    """Shows the audit entries on the page of a call, with their reasons readable.

    Nobody adds, changes or deletes an entry. A person who may view the audit
    entries reads them here.
    """

    shown_fields = (
        "requester",
        "origin_reference",
        "actor",
        "person",
        "rule",
    )

    model = AuditEntry
    fields = (
        "created_at",
        "requester",
        "origin_reference",
        "rights_class",
        "actor",
        "person",
        "rule",
        "rule_version",
        "shown_old_status",
        "shown_new_status",
        "shown_reason_code",
    )
    readonly_fields = tuple(name for name in fields if name != "rule_version")

    @admin.display(description=AuditEntry._meta.get_field("reason_code").verbose_name)
    def shown_reason_code(self, entry: AuditEntry) -> SafeString | str:
        """Return the label of the stored code of the entry."""
        return _coded_label(entry.reason_code)

    def get_fields(
        self, request: HttpRequest, obj: models.Model | None = None
    ) -> list[Any]:
        """Put the link of the cited version where its number was."""
        column = _cited_version(request, self.admin_site)
        return [column if name == "rule_version" else name for name in self.fields]

    def get_readonly_fields(
        self, request: HttpRequest, obj: models.Model | None = None
    ) -> list[Any]:
        """Declare the link of the cited version as read-only."""
        return [
            *super().get_readonly_fields(request, obj),
            _cited_version(request, self.admin_site),
        ]

    def get_queryset(self, request: HttpRequest) -> models.QuerySet:
        """Load the persons that an entry cites with the entries: one query."""
        return (
            super().get_queryset(request).select_related("requester", "actor", "person")
        )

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
        """Refuse the deletion: only the command ``purge_audit`` removes entries."""
        return False

    def has_view_permission(
        self, request: HttpRequest, obj: models.Model | None = None
    ) -> bool:
        """Show the entries to a person who may view the audit entries."""
        return request.user.has_perm("reststroke.view_auditentry")


class ServerFilter(admin.SimpleListFilter):
    """Filters the calls by the server of the tool, names with hidden characters shown."""

    title = _("server of the tool")
    parameter_name = "server"

    def lookups(
        self, request: HttpRequest, model_admin: admin.ModelAdmin
    ) -> list[tuple[str, str]]:
        """Return each server name that a call holds."""
        names = (
            model_admin.get_queryset(request)
            .order_by("server_name")
            .values_list("server_name", flat=True)
            .distinct()
        )
        return [(name, show_hidden(name)) for name in names]

    def queryset(
        self, request: HttpRequest, queryset: models.QuerySet
    ) -> models.QuerySet:
        """Keep the calls of the chosen server."""
        if self.value() is None:
            return queryset
        return queryset.filter(server_name=self.value())


class _SafeDateChangeList(ChangeList):
    """A list that answers a period out of the range of ``datetime`` with an error.

    Django 6.1 computes the end of the date drill-down outside its ``try``, so
    the year 9999 (to its end) and a year too large for ``datetime()`` give a
    500. Django fixed it on its main branch only; remove this class when the
    lowest Django that reststroke supports has the fix.
    """

    def get_filters(self, request: HttpRequest) -> Any:
        try:
            return super().get_filters(request)
        except (ValueError, OverflowError) as error:
            raise IncorrectLookupParameters(error) from error


_DECISIONS_GROUP = (
    f"{Decision._meta.get_field('call').remote_field.get_accessor_name()}-group"
)


@admin.register(Call)
class CallAdmin(_ReadOnlyAdmin):
    """Shows the calls.

    Only the decision buttons change a call. The names of the tool are copied
    on the call, so a call whose tool is removed stays readable.
    """

    sign_in_checked_in_view = frozenset(
        {"reststroke_call_accept", "reststroke_call_refuse"}
    )

    shown_fields = (
        "agent",
        "requester",
    )

    inlines = (DecisionInline, AuditEntryInline)

    list_display = (
        "shown_call",
        "agent",
        "requester",
        "requester_proof",
        "status",
        "rights_class",
        "outcome",
        "created_at",
        "deadline",
    )
    list_select_related = ("agent", "requester")
    list_filter = (
        "status",
        "rights_class",
        "outcome",
        "agent",
        ("kind", _KindFilter),
        ServerFilter,
    )
    date_hierarchy = "created_at"

    def get_changelist(self, request: HttpRequest, **kwargs: Any) -> type[ChangeList]:
        """Return the list class that guards the date drill-down."""
        return _SafeDateChangeList

    search_fields = (
        "tool_name",
        "server_name",
        f"requester__{get_user_model().USERNAME_FIELD}",
        "origin_reference",
        "session__reference",
    )
    search_help_text = _(
        "Tool, server, requester, origin reference, session, call number or "
        "stable identifier."
    )

    def get_search_results(
        self, request: HttpRequest, queryset: models.QuerySet, search_term: str
    ) -> tuple[models.QuerySet, bool]:
        """Add the call number and the stable identifier to the text search.

        A search text that is only digits also finds the call of that number.
        A text that reads as a UUID, in upper case, with no hyphens or with
        spaces around it, also finds the call of that stable identifier. The
        rows come from the queryset that the list gives, so a person finds only
        the calls that the list shows. Any other text searches as before.
        """
        found, may_have_duplicates = super().get_search_results(
            request, queryset, search_term
        )
        text = search_term.strip()
        by_value = models.Q()
        if text.isascii() and text.isdigit():
            # int() refuses a text of more than 4300 digits.
            with suppress(ValueError):
                by_value |= models.Q(pk=int(text))
        with suppress(ValueError):
            by_value |= models.Q(stable_id=uuid.UUID(text))
        if not by_value:
            return found, may_have_duplicates
        return queryset.filter(models.Q(pk__in=found.values("pk")) | by_value), False

    fieldsets = (
        (
            _("Call"),
            {
                "fields": (
                    "shown_call",
                    "status",
                    "outcome",
                    "rights_class",
                    "shown_level",
                    "shown_approvals",
                )
            },
        ),
        (
            _("Requester and agent"),
            {
                "fields": (
                    "requester",
                    "requester_proof",
                    "agent",
                    "shown_session",
                    "shown_origin_reference",
                )
            },
        ),
        (
            _("Texts sent by the agent (not verified)"),
            {
                "fields": (
                    "shown_requester_message",
                    "shown_justification",
                    "shown_evidence",
                )
            },
        ),
        (_("Arguments"), {"fields": ("shown_arguments",)}),
        (
            _("Time and integrity"),
            {
                "fields": (
                    "created_at",
                    "deadline",
                    "fingerprint",
                    "stable_id",
                    "content_emptied_at",
                )
            },
        ),
    )
    readonly_fields = (
        "shown_call",
        "shown_level",
        "shown_approvals",
        "shown_session",
        "shown_origin_reference",
        "shown_requester_message",
        "shown_justification",
        "shown_evidence",
        "shown_arguments",
    )

    @admin.display(description=_("call"), ordering="created_at")
    def shown_call(self, call: Call) -> str:
        """Return the server, the tool and the number, hidden characters shown."""
        return show_hidden(str(call))

    @admin.display(description=Call._meta.get_field("level").verbose_name)
    def shown_level(self, call: Call) -> str:
        """Return the sensitivity level, with the rule and version that gave it.

        A call that waits shows the level that the check uses now
        (``requirements_now()``), as the decision page and the block of its
        approvals do: a rule activated after the arrival can have raised it. A
        call that is decided shows the level of its arrival, the one that it
        was decided under.
        """
        if call.status == CallStatus.PENDING:
            return requirements_level_text(requirements_now(call))
        return level_text(call.level, call.level_rule, call.level_rule_version)

    @admin.display(description=_("approvals needed"))
    def shown_approvals(self, call: Call) -> str:
        """Return the number of approvals, with the tool or the rule that set it.

        A call that waits shows the number that the check uses now
        (``requirements_now()``), as its level does. A call that is decided
        shows the number of its arrival, because it stores no other.
        """
        if call.status == CallStatus.PENDING:
            requirements = requirements_now(call)
            return approvals_text(requirements.approvals, requirements.approvals_source)
        return approvals_text(
            call.approvals_needed,
            stored_source(call.approvals_rule, call.approvals_rule_version),
        )

    @admin.display(description=Call._meta.get_field("session").verbose_name)
    def shown_session(self, call: Call) -> str:
        """Return the reference of the session, hidden characters shown."""
        return show_hidden(call.session.reference)

    @admin.display(description=Call._meta.get_field("origin_reference").verbose_name)
    def shown_origin_reference(self, call: Call) -> str:
        """Return the origin reference, hidden characters shown."""
        return show_hidden(call.origin_reference)

    @admin.display(description=Call._meta.get_field("requester_message").verbose_name)
    def shown_requester_message(self, call: Call) -> str:
        """Return the message of the requester, hidden characters shown."""
        if call.content_emptied_at:
            return EMPTIED_TEXT
        return "\n".join(show_lines(call.requester_message))

    @admin.display(description=Call._meta.get_field("justification").verbose_name)
    def shown_justification(self, call: Call) -> str:
        """Return the justification, hidden characters shown."""
        if call.content_emptied_at:
            return EMPTIED_TEXT
        return "\n".join(show_lines(call.justification))

    @admin.display(description=Call._meta.get_field("evidence").verbose_name)
    def shown_evidence(self, call: Call) -> str:
        """Return the evidence, hidden characters shown."""
        if call.content_emptied_at:
            return EMPTIED_TEXT
        return "\n".join(show_lines(call.evidence))

    @admin.display(description=Call._meta.get_field("arguments").verbose_name)
    def shown_arguments(self, call: Call) -> SafeString | str:
        """Return the arguments as indented JSON, hidden characters shown."""
        if call.content_emptied_at:
            return EMPTIED_TEXT
        if call.arguments is None:
            return ""
        text = json.dumps(call.arguments, indent=2, ensure_ascii=False, sort_keys=True)
        return format_html("<pre>{}</pre>", "\n".join(show_lines(text)))

    def history_view(
        self,
        request: HttpRequest,
        object_id: str,
        extra_context: dict[str, Any] | None = None,
    ) -> HttpResponse:
        """Send a reader who may view the call to its decisions and audit entries.

        The page of Django lists only the changes made with the admin forms,
        and a call has none: it says that the object has no change history,
        while reststroke stores the decisions and the audit entries of the call
        and shows them on its page. The decisions come first on that page, and
        the audit entries follow for a person who may view them. Any other
        request goes to the standard view, which refuses it.
        """
        obj = self.get_object(request, unquote(object_id))
        if obj is None or not self.has_view_or_change_permission(request, obj):
            return super().history_view(request, object_id, extra_context)
        change = reverse("admin:reststroke_call_change", args=[obj.pk])
        return HttpResponseRedirect(f"{change}#{_DECISIONS_GROUP}")

    def get_urls(self) -> list[URLPattern]:
        """Put the decision pages before the patterns of Django.

        The outcome comes from the URL, never from the form. Both pages, and the
        state that they ask while they are open, go through the access control of
        the admin.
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
            path(
                "<path:object_id>/state/",
                self.admin_site.admin_view(self.state_view),
                name="reststroke_call_state",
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
        """Show the call as the inbox does to a person who may decide it.

        They get the sheet of the call above the fields, in any status, with a link
        to each decision page while the call waits. The sheet gives no link to an
        acceptance that the page would refuse.

        Any other person reads the fields that their right to view gives, and no
        sheet: it tells facts that come from the audit entries, and a right to view
        the calls does not give these. A call that waits and needs more than one
        approval also shows them the count, its source and who accepted
        (``approval_state()``).
        """
        if obj is not None and decision_refusal(request.user, obj) is None:
            context |= {
                **call_context(request, obj, _call_page),
                "accept_url": reverse("admin:reststroke_call_accept", args=[obj.pk]),
                "refuse_url": reverse("admin:reststroke_call_refuse", args=[obj.pk]),
            }
        elif obj is not None:
            context["approvals"] = approval_state(
                obj, request.user, requirements_now(obj)
            )
        return super().render_change_form(request, context, add, change, form_url, obj)

    def _viewable_call(self, request: HttpRequest, object_id: str) -> Call:
        """Return the call of the URL, or raise when it is gone or not to be viewed.

        The right to view is the one of the person, with no regard to the sign-in
        way: the decision pages ask the way themselves, after this, because a
        refused attempt of a person who may view the call is audited.
        """
        call = self.get_object(request, unquote(object_id))
        if call is None:
            raise Http404
        if not admin.ModelAdmin.has_view_permission(self, request, call):
            raise PermissionDenied
        return call

    def state_view(self, request: HttpRequest, object_id: str) -> HttpResponse:
        """Return the state of a call as JSON, for its open decision page.

        It changes nothing, and answers only a person who may open that page.
        """
        call = self._viewable_call(request, object_id)
        if decision_refusal(request.user, call) is not None:
            raise PermissionDenied
        return refresh_answer(request, call)

    def _post_decision(
        self, request: HttpRequest, call: Call, outcome: str
    ) -> HttpResponse | ReasonForm | CopyField:
        """Decide the call of a POST, and return where the person goes next.

        Returns:
            A redirect, or the form of the refusal when its page must come back
            with the call as it is now: the refusal has no reason or lacks its
            details, or it came too late because the content of the call changed.
            The field of the copy when the acceptance lacked the right value: the
            page comes back with the text that the person typed.
        """
        change_url = reverse("admin:reststroke_call_change", args=[call.pk])
        refuse_url = reverse("admin:reststroke_call_refuse", args=[call.pk])
        form = reason_form(call, request.user, request.POST)
        reason_code, details = (
            form.for_decide() if outcome == Decision.Outcome.REFUSED else ("", "")
        )
        posted = request.POST.get("fingerprint", "")
        personal = outcome == Decision.Outcome.ACCEPTED and bool(
            request.POST.get("personal_rule")
        )
        try:
            decision = decide(
                call,
                request.user,
                outcome,
                details,
                reason_code=reason_code,
                fingerprint=posted,
                personal_rule=personal,
                copied_value=request.POST.get(COPY_FIELD),
                request=request,
            )
        except Call.DoesNotExist as gone:
            # The audit purge removed the call after the page read it.
            if not sign_in_allowed_for_page(request):
                return sign_in_refused(request)
            raise Http404 from gone
        except InvalidReason:
            self.message_user(request, form.top_line(), messages.ERROR)
            return form
        except DecisionRefused as refused:
            # The entry of the refused attempt is written. The person gets the 403
            # page, not a redirect: the view returns it, so that a request inside
            # a transaction keeps the entry.
            if refused_for_sign_in(refused, request):
                return sign_in_refused(request)
            if fingerprint_was_missing(refused, call, posted):
                self.message_user(request, str(NO_FINGERPRINT_MESSAGE), messages.ERROR)
                return HttpResponseRedirect(change_url)
            call.refresh_from_db(fields=["status"])
            if already_done(
                refused.reason_code,
                call,
                request.user,
                outcome,
                reason_code,
                details,
                posted,
            ):
                rule = rule_of_first_click(call, request.user, personal)
                self._say_done(request, call, outcome, rule)
                return HttpResponseRedirect(change_url)
            if refused.reason_code == VALUE_NOT_COPIED:
                field = copy_field_now(
                    call, request.user, request.POST.get(COPY_FIELD, ""), refused=True
                )
                self.message_user(request, top_line(field), messages.ERROR)
                return field
            self.message_user(
                request, click_message(refused.reason_code), messages.ERROR
            )
            if refused_too_late(refused, outcome):
                return reason_form(call, request.user, typed=request.POST)
            if refused.reason_code == FINGERPRINT_MISMATCH:
                return HttpResponseRedirect(refuse_url)
        else:
            self._say_done(request, decision.call, outcome, decision.personal_rule)
        return HttpResponseRedirect(change_url)

    def _say_done(
        self,
        request: HttpRequest,
        call: Call,
        outcome: str,
        personal_rule: Rule | None,
    ) -> None:
        """Add the messages of a decision that is recorded."""
        add_message_once(
            request, messages.SUCCESS, done_text(call, request.user, outcome)
        )
        if personal_rule is not None:
            add_message_once(
                request, messages.INFO, personal_rule_message(personal_rule)
            )

    @method_decorator(sensitive_post_parameters(COPY_FIELD))
    def decide_view(
        self, request: HttpRequest, object_id: str, outcome: str
    ) -> HttpResponse:
        """Show the call that waits, and decide it on a POST.

        The decision concerns the call of the URL only. The POST carries the
        fingerprint of what the page showed, and always goes through
        ``decide()``, which checks the right, the status and the fingerprint
        and audits a refusal. The view catches the refusal and redirects, so
        that a request inside a transaction keeps the audit entry. A refusal
        that comes too late because the content changed, a refusal with no reason
        or without its details, and the button that asks for the new content, give
        the page of the refusal back with the new content and the typed text; none
        of them decides.

        Both pages check the sign-in way themselves, because their POST must
        reach ``decide()``, which audits the refused attempt of a person who
        may view the call. Whatever the call, the page and the answer of a way
        that is not allowed are the 403 of ``sign_in_refused()``: a call that is
        missing, or that the person may not view, gets it with no entry.
        """
        try:
            call = self._viewable_call(request, object_id)
        except (Http404, PermissionDenied):
            if not sign_in_allowed_for_page(request):
                return sign_in_refused(request)
            raise
        change_url = reverse("admin:reststroke_call_change", args=[call.pk])
        refuse_url = reverse("admin:reststroke_call_refuse", args=[call.pk])
        form = copy = None
        checking = (
            outcome == Decision.Outcome.ACCEPTED
            and request.method == "POST"
            and CHECK_COPY in request.POST
        )
        if request.method == "POST":
            if SHOW_NEW_CONTENT in request.POST:
                form = reason_form(call, request.user, typed=request.POST)
            elif not checking:
                done = self._post_decision(request, call, outcome)
                if isinstance(done, HttpResponse):
                    return done
                if isinstance(done, CopyField):
                    copy = done
                else:
                    form = done
        if not sign_in_allowed_for_page(request):
            return sign_in_refused(request)
        if decision_refusal(request.user, call) is not None:
            raise PermissionDenied
        if call.status != CallStatus.PENDING:
            self.message_user(
                request,
                (
                    click_message(ALREADY_DECIDED)
                    if checking
                    else str(DECISION_MESSAGES[ALREADY_DECIDED])
                ),
                messages.ERROR,
            )
            return HttpResponseRedirect(change_url)
        accepting = outcome == Decision.Outcome.ACCEPTED
        if accepting:
            blocker = acceptance_blocker(call, request.user, call.compute_fingerprint())
            if blocker is not None:
                self.message_user(
                    request,
                    (
                        click_message(blocker)
                        if checking
                        else str(DECISION_MESSAGES[blocker])
                    ),
                    messages.ERROR,
                )
                return HttpResponseRedirect(
                    refuse_url if blocker == FINGERPRINT_MISMATCH else change_url
                )
        if checking:
            copy = copy_field_now(
                call, request.user, request.POST.get(COPY_FIELD, ""), refused=False
            )
            if copy.error:
                self.message_user(request, top_line(copy), messages.ERROR)
        shown = call_context(request, call, _call_page, form, copy)
        context = {
            **self.admin_site.each_context(request),
            **shown,
            "title": _("Accept a call") if accepting else _("Refuse a call"),
            "opts": self.opts,
            "controls": (
                "admin/reststroke/call/accept_form.html"
                if accepting
                else "reststroke/call/refusal.html"
            ),
            "page_url": change_url,
            "accept_url": reverse("admin:reststroke_call_accept", args=[call.pk]),
            "refuse_url": refuse_url,
            "state_url": state_url(
                reverse("admin:reststroke_call_state", args=[call.pk]),
                shown["decision_view"],
                shown["fingerprint"],
                acceptance=shown["acceptance"],
                typed_text=not accepting,
                copy_text=accepting and shown["copy_field"].shown,
            ),
        }
        return TemplateResponse(request, "admin/reststroke/call/decide.html", context)
