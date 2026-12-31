from typing import Any

from django import forms
from django.contrib import admin, messages
from django.contrib.admin.utils import unquote
from django.core.exceptions import PermissionDenied, ValidationError
from django.forms import ModelForm
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import URLPattern, path, reverse
from django.utils.html import format_html
from django.utils.safestring import SafeString
from django.utils.translation import gettext_lazy as _

from reststroke.admin.base import (
    FreshPageAdmin,
    _KindFilter,
    _NamesHoldersAdmin,
    _ReadOnlyAdmin,
)
from reststroke.admin.shown import shown_label
from reststroke.models import (
    KindOfWork,
    Tool,
    ToolApprovalsEntry,
    ToolMainArgumentEntry,
    ToolMarkEntry,
    ToolReview,
)
from reststroke.rights import (
    can_write_rules,
)
from reststroke.rules.activations import (
    NO_RIGHT_TO_WRITE_RULES,
)
from reststroke.rules.in_force import accept_rule_in_force
from reststroke.tools.reviews import (
    DEFINITION_CHANGED,
    DEFINITION_UNKNOWN,
    NOT_TO_REVIEW,
    ReviewRefused,
    changes_since_review,
    definition_text,
    review_tool,
)
from reststroke.utils.characters import show_hidden

_UNKNOWN_DEFINITION = _(
    "No stored tool list holds the definition of this tool, so it cannot be "
    "reviewed: no list has reported it yet, or the last report of its server was "
    "refused (see the log of reststroke). It can be reviewed after a tool list of "
    "its server is stored."
)

_REVIEW_MESSAGES = {
    NO_RIGHT_TO_WRITE_RULES: _("You cannot write the rules on this tool."),
    NOT_TO_REVIEW: _("This tool does not wait for a review."),
    DEFINITION_UNKNOWN: _UNKNOWN_DEFINITION,
    DEFINITION_CHANGED: _(
        "The tool changed since the page showed it. Read it again before you review it."
    ),
}


@admin.register(KindOfWork)
class KindOfWorkAdmin(_NamesHoldersAdmin):
    """Adds, renames and deletes the kinds of work, with the model permissions.

    A kind gives no right, so the model permissions are enough. A kind that a
    tool, a rule text, a rule version or a call has is not deleted: the delete page
    names each type of row that holds it, with its number.
    The text "what to check" is written here under the same permissions:
    the decision view shows it for each call of a tool of this kind.
    """

    shown_fields = ("name",)

    actions = None
    fields = ("name", "what_to_check")
    list_display = ("name",)
    search_fields = ("name",)


def _declared_names(declaration: object) -> list[str]:
    """Return the sorted argument names of a declaration, or [] when it is no mapping."""
    return sorted(declaration) if isinstance(declaration, dict) else []


class _ToolForm(ModelForm):
    """The form of a tool: the main argument is a choice among the declared ones.

    The list offers the arguments of the stored declaration, so a person saves
    a new argument first, then chooses it. The save checks the name against the
    declaration that the same form sends, so no save stores a new choice that
    its own declaration does not hold. The stored name stays accepted when it
    is unchanged, so that a new declaration can drop it. The list then keeps
    it, marked as no longer declared, so that the change is seen and a save of
    another field does not clear it.
    """

    main_argument = forms.CharField(
        label=Tool._meta.get_field("main_argument").verbose_name,
        help_text=Tool._meta.get_field("main_argument").help_text,
        required=False,
        strip=False,
        widget=forms.Select,
    )

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        names = _declared_names(self.instance.arguments)
        choices = [("", _("No main argument"))]
        choices += [(name, show_hidden(name)) for name in names]
        stored = self.instance.main_argument
        if stored and stored not in names:
            label = _("%(name)s (no longer declared)") % {"name": show_hidden(stored)}
            choices.append((stored, label))
        self.fields["main_argument"].widget.choices = choices

    def clean(self) -> dict[str, Any]:
        """Refuse a new main argument that the declaration of this save does not hold.

        The name that the tool already stores stays accepted. When the
        declaration failed its own check, the form is invalid already and
        there is nothing to check the name against. A form without that field
        checks the name against the stored declaration.
        """
        cleaned = super().clean()
        name = cleaned.get("main_argument")
        declaration = cleaned.get("arguments", self.instance.arguments)
        if (
            name
            and "arguments" not in self.errors
            and name != self.instance.main_argument
            and name not in _declared_names(declaration)
        ):
            self.add_error(
                "main_argument",
                ValidationError(
                    _("This tool does not declare this argument."),
                    code="invalid_choice",
                ),
            )
        return cleaned


class _RaiseOnlyToolForm(_ToolForm):
    """Refuses what only a superuser may do on a tool.

    Two changes weaken the check of the later calls: a number of approvals
    below the one that the tool holds, and the removal of the mark "may send data
    out" while an "accept" rule is in force on the tool. The rules are read at
    the save, so a rule activated after the page was shown counts.
    """

    def clean_sends_data_out(self) -> bool:
        marked = self.cleaned_data["sends_data_out"]
        if (
            not marked
            and self.instance.sends_data_out
            and accept_rule_in_force(self.instance)
        ):
            raise ValidationError(
                _(
                    'Only a superuser can remove this mark while an "accept" rule '
                    "is in force on the tool."
                ),
                code="superuser_only",
            )
        return marked

    def clean_approvals_needed(self) -> int:
        number = self.cleaned_data["approvals_needed"]
        if number < self.instance.approvals_needed:
            raise ValidationError(
                _("Only a superuser can lower the number of approvals."),
                code="superuser_only",
            )
        return number


@admin.register(Tool)
class ToolAdmin(FreshPageAdmin):
    """Sets the mark "may send data out", the declaration and the kind of work.

    The model permissions are not enough: a person also needs the right to
    write rules on the tool, because removing the mark lets an "accept" rule
    apply. A broken declaration is refused with what breaks it
    (``Tool.clean()``), and a new declaration makes the tool to review.
    The kind of work needs the same right, because it is on the same
    page; a change of it does not make the tool to review and has no record of
    its own, because it lets no rule apply. The text "what to check", the
    sentence "what it does" and the main argument are
    on the same page under the same right, and have the same rules; that right
    is checked by ``has_change_permission()``, for the save too. The number
    of approvals is on the same page under the same right; only a
    superuser can lower it (``get_form()``), and each change of it is recorded
    with its actor in a ``ToolApprovalsEntry``. A change of the main argument
    that the check uses, or of its mark ``target``, is recorded in a
    ``ToolMainArgumentEntry``, also when a new declaration causes it. Only a
    superuser removes the mark while an "accept" rule is in force on the tool
    (``get_form()``). No tool is added or deleted here, and each change of the
    mark is recorded with its actor. No bulk action and no editable column: the
    form of the change page is the only way to change the mark. A save from a
    page that is out of date is refused (``FreshPageAdmin``).
    """

    shown_fields = (
        "server",
        "name",
        "kind",
        "what_it_does",
        "what_to_check",
    )

    actions = None
    form = _ToolForm
    fields = (
        "server",
        "name",
        "what_it_does",
        "arguments",
        "main_argument",
        "sends_data_out",
        "approvals_needed",
        "kind",
        "what_to_check",
        "created_at",
        "review",
    )
    readonly_fields = ("server", "name", "created_at", "review")
    list_display = (
        "server",
        "name",
        "kind_of_work",
        "sends_data_out",
        "to_review",
        "created_at",
    )
    list_filter = ("sends_data_out", "server", ("kind", _KindFilter))
    list_select_related = ("kind",)

    @admin.display(
        description=_("kind of work"), ordering="kind__name", empty_value=_("No kind")
    )
    def kind_of_work(self, obj: Tool) -> str | None:
        """Show the kind of the tool in visible form, or "No kind"."""
        return None if obj.kind is None else shown_label(obj.kind)

    @admin.display(description=Tool._meta.get_field("main_argument").verbose_name)
    def safe_main_argument(self, obj: Tool) -> str:
        """Show the main argument as read-only text, and say when it is not declared.

        ``ShownNames`` takes this display for the field when the page is read-only.
        """
        if not obj.main_argument:
            return str(self.get_empty_value_display())
        text = show_hidden(obj.main_argument)
        if not obj.main_argument_in_force:
            return _("%(name)s (no longer declared)") % {"name": text}
        return text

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
            "tool": tool,
            "server_name": show_hidden(tool.server),
            "tool_name": show_hidden(tool.name),
            "definition_text": definition_text(tool.definition_view()),
            "changes": changes_since_review(tool),
            "known": bool(tool.definition),
            "unknown_text": _UNKNOWN_DEFINITION,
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

    def get_form(
        self, request: HttpRequest, obj: Tool | None = None, **kwargs: Any
    ) -> type[ModelForm]:
        """Give a person who is not a superuser a form that weakens nothing.

        A superuser may set any number of approvals from 1 and remove the mark
        at any time. Any other person may only raise the number: a lower number
        weakens the check of the later calls, and a person who can change the
        tool and decide its calls could set 1 and decide alone. Such a person
        removes the mark only while no "accept" rule is in force on the tool.
        """
        if obj is not None and not request.user.is_superuser:
            kwargs["form"] = _RaiseOnlyToolForm
        return super().get_form(request, obj, **kwargs)

    def save_model(
        self, request: HttpRequest, obj: Tool, form: ModelForm, change: bool
    ) -> None:
        """Save the tool and record the actor of each change that the record keeps.

        A change of the mark, of the number of approvals, or of the main
        argument that the check uses (its name or its mark ``target``, whether
        by the choice or by the declaration) writes one record in the same
        transaction as the save. The page locks the row, so the stored tool
        read here is the one that the save replaces.
        """
        before = Tool.objects.get(pk=obj.pk)
        super().save_model(request, obj, form, change)
        old = (before.main_argument_in_force, before.main_argument_is_target)
        new = (obj.main_argument_in_force, obj.main_argument_is_target)
        if old != new:
            ToolMainArgumentEntry.objects.create(
                tool=obj,
                server_name=obj.server,
                tool_name=obj.name,
                actor=request.user,
                old_argument=old[0],
                old_is_target=old[1],
                new_argument=new[0],
                new_is_target=new[1],
            )
        if "approvals_needed" in form.changed_data:
            ToolApprovalsEntry.objects.create(
                tool=obj,
                server_name=obj.server,
                tool_name=obj.name,
                actor=request.user,
                approvals_needed=obj.approvals_needed,
            )
        if "sends_data_out" in form.changed_data:
            ToolMarkEntry.objects.create(
                tool=obj,
                server_name=obj.server,
                tool_name=obj.name,
                actor=request.user,
                sends_data_out=obj.sends_data_out,
            )


@admin.register(ToolApprovalsEntry)
class ToolApprovalsEntryAdmin(_ReadOnlyAdmin):
    """Shows who set the number of approvals of a tool, with filters."""

    shown_fields = (
        "tool",
        "server_name",
        "tool_name",
        "actor",
    )

    actions = None
    list_display = (
        "__str__",
        "created_at",
        "server_name",
        "tool_name",
        "actor",
        "approvals_needed",
    )
    list_filter = ("server_name", "created_at")
    list_select_related = ("actor",)


@admin.register(ToolMainArgumentEntry)
class ToolMainArgumentEntryAdmin(_ReadOnlyAdmin):
    """Shows who changed the main argument that the check uses, with filters."""

    shown_fields = (
        "tool",
        "server_name",
        "tool_name",
        "actor",
        "old_argument",
        "new_argument",
    )

    actions = None
    list_display = (
        "__str__",
        "created_at",
        "server_name",
        "tool_name",
        "actor",
        "old_argument",
        "old_is_target",
        "new_argument",
        "new_is_target",
    )
    list_filter = ("server_name", "created_at")
    list_select_related = ("actor",)


@admin.register(ToolMarkEntry)
class ToolMarkEntryAdmin(_ReadOnlyAdmin):
    """Shows who set or removed the mark "may send data out", with filters."""

    shown_fields = (
        "tool",
        "server_name",
        "tool_name",
        "actor",
    )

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


@admin.register(ToolReview)
class ToolReviewAdmin(_ReadOnlyAdmin):
    """Shows who reviewed which definition of which tool, with filters.

    The definition that the person saw shows each hidden character as an
    escape, as on the review page.
    """

    shown_fields = (
        "tool",
        "server_name",
        "tool_name",
        "actor",
    )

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
            '<pre class="reststroke-wrap">{}</pre>',
            definition_text(record.seen),
        )
