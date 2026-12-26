from datetime import date, datetime
from typing import Any

from django import forms
from django.contrib import admin
from django.contrib.admin.options import TO_FIELD_VAR
from django.contrib.admin.utils import flatten_fieldsets, unquote
from django.core.exceptions import ValidationError
from django.db import models, router, transaction
from django.http import HttpRequest, HttpResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.functional import lazy
from django.utils.html import format_html
from django.utils.http import urlencode
from django.utils.safestring import SafeString
from django.utils.text import capfirst, format_lazy
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from reststroke.admin.shown import ShownNamesAdmin, ShownRelatedFilter
from reststroke.agent_lists import one_change
from reststroke.models import AuditEntry, Rule, WaitingRuleText
from reststroke.pages.reasons import reason_label
from reststroke.right_entries import acting_as
from reststroke.statuses import CallStatus
from reststroke.utils.fingerprint import canonical_digest

_zone_name = lazy(timezone.get_default_timezone_name, str)


def with_zone_name(help_text: Any) -> Any:
    """Return the help text of a field of a day, with the time zone of the project.

    A reader in another time zone cannot otherwise tell the moment when a day
    starts. ``TIME_ZONE`` is not in the model, so the admin adds the name to the
    form field and no migration depends on it.
    """
    return format_lazy(
        "{} {}",
        help_text,
        format_lazy(_("The time zone of the project is {zone}."), zone=_zone_name()),
    )


def _with_code_tooltip(code: str, label: str) -> SafeString | str:
    """Return a label with its code as the tooltip; a code with no label stays as is."""
    if label == code:
        return code
    return format_html('<span title="{}">{}</span>', code, label)


def _coded_label(code: str) -> SafeString | str:
    """Return the label of a stored reason code, with the code as its tooltip.

    The tooltip lets a developer find the code that the log and the gate show.
    A code with no label shows as itself, with no tooltip.
    """
    return _with_code_tooltip(code, reason_label(code))


def status_label(status: str) -> str:
    """Return the label of a stored call status; a value with no label stays as is."""
    return str(CallStatus(status).label) if status in CallStatus.values else status


def _coded_status(status: str) -> SafeString | str:
    """Return the label of a stored call status, with the status as its tooltip.

    The old status of a new call is empty and shows empty.
    """
    return _with_code_tooltip(status, status_label(status))


class ShownStatusesMixin:
    """Shows the two statuses of an audit entry as labels, with the status as tooltip.

    The two fields have no ``choices``, because that needs a migration, so the
    admin does the work. Both columns still sort on the stored value.
    """

    @admin.display(
        description=AuditEntry._meta.get_field("old_status").verbose_name,
        ordering="old_status",
    )
    def shown_old_status(self, entry: AuditEntry) -> SafeString | str:
        """Return the label of the old status of the entry."""
        return _coded_status(entry.old_status)

    @admin.display(
        description=AuditEntry._meta.get_field("new_status").verbose_name,
        ordering="new_status",
    )
    def shown_new_status(self, entry: AuditEntry) -> SafeString | str:
        """Return the label of the new status of the entry."""
        return _coded_status(entry.new_status)


class LockedChangeAdmin(ShownNamesAdmin):
    """Store nothing, and say so, when a save finds that a delete removed the row.

    The default ``save_model()`` of Django runs an ``UPDATE`` and, when that
    finds no row, an ``INSERT``: a delete that commits between the read of the
    page and its save would be undone, and the page would show its success
    message. On a change, ``save_model()`` first locks the row and raises
    the ``DoesNotExist`` of the model when no row is left. ``changeform_view()``
    runs the page in one transaction, so the error leaves nothing of the save;
    it is caught outside that transaction, and the page gives the answer of
    Django when the delete ends before the page reads the row: the warning that
    the object does not exist, with no success message. A delete that starts
    after the lock waits for the page, then removes the row.
    """

    def save_model(
        self, request: HttpRequest, obj: Any, form: Any, change: bool
    ) -> None:
        """Lock the stored row of a change, then save."""
        if change:
            type(obj)._base_manager.select_for_update(no_key=True).get(pk=obj.pk)
        super().save_model(request, obj, form, change)

    def changeform_view(
        self,
        request: HttpRequest,
        object_id: str | None = None,
        form_url: str = "",
        extra_context: dict[str, Any] | None = None,
    ) -> HttpResponse:
        """Show the page; answer "does not exist" when the save found no row."""
        try:
            return super().changeform_view(request, object_id, form_url, extra_context)
        except self.model.DoesNotExist:
            return self._row_is_gone(request, object_id)

    def _row_is_gone(self, request: HttpRequest, object_id: str | None) -> HttpResponse:
        """Return the answer of Django for an object that does not exist."""
        return self._get_obj_does_not_exist_redirect(
            request, self.model._meta, object_id
        )


PAGE_FINGERPRINT = "page_fingerprint"

_OUT_OF_DATE = _(
    "This page is out of date: its values may have changed since you opened it. "
    "Nothing is saved. Copy your text, then open the page again."
)


class _PageFingerprintForm(forms.Form):
    """Carry the fingerprint of the values that the page showed, and check it.

    The hidden field holds the digest of the model fields of the form, as
    ``form.initial`` shows them. A form built on a POST reads the row under the
    lock of ``FreshPageAdmin``, so a different digest means that a change
    committed after the page was shown. The refusal is the only error: another
    message, such as "Only a superuser can lower the number of approvals.",
    would blame a field that the person did not touch.
    """

    page_fingerprint = forms.CharField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.initial[PAGE_FINGERPRINT] = self._shown_digest()

    def _shown_digest(self) -> str:
        """Return the digest of the values of the model fields that the form shows.

        The digest takes only the model fields, because a host can add other
        fields to the form.
        """
        opts = self._meta.model._meta
        lists = {field.name for field in opts.many_to_many}
        columns = lists | {field.name for field in opts.concrete_fields}
        shown: dict[str, object] = {}
        for name in self.fields:
            if name not in columns:
                continue
            value = self.initial.get(name)
            if name in lists:
                value = sorted(str(getattr(item, "pk", item)) for item in value or ())
            elif isinstance(value, date) and not isinstance(value, datetime):
                value = value.isoformat()
            shown[name] = value
        return canonical_digest(shown).hex()

    def full_clean(self) -> None:
        """Replace each error by the refusal when the page is out of date."""
        super().full_clean()
        sent = self.data.get(self.add_prefix(PAGE_FINGERPRINT))
        if self.is_bound and sent != self.initial[PAGE_FINGERPRINT]:
            self._errors.clear()
            self.add_error(None, _OUT_OF_DATE)


class FreshPageAdmin(LockedChangeAdmin):
    """Refuse a save from a page that shows values that are no longer the stored ones.

    ``save_model()`` writes every field of the page back, so a save from a page
    opened before another change would undo that change, and nobody would see
    it. The page carries a fingerprint of the values that it can change (a
    hidden field of the form, ``_PageFingerprintForm``). A POST first locks the
    row, in the transaction of the page and before the form reads it, so that a
    change cannot commit between the read and the save; the form then compares
    the fingerprint with the stored values, and the page answers that it is out
    of date when they differ, or when the fingerprint is missing. Nothing is
    stored and nothing is recorded. HTTP gives the same answer to the same
    problem: a condition on the state that the client read (RFC 9110, section
    13.1.1). The other pages that use ``LockedChangeAdmin`` write no mark, no
    key and no stop, and do not need this.

    Only the form of a change gets the fingerprint, and only for a person who
    may change the object: the page of a person with the view permission shows
    each field as read-only text. The input is added to the last fieldset when
    the page renders, so the fieldsets of a host need no change.

    Attributes:
        lock_no_key: Whether the lock lets a row that refers to the object be
            added meanwhile (``FOR NO KEY UPDATE``). The page of an agent sets
            it to False: a requester that code adds between the check and the
            write of the lists would be removed again.
    """

    lock_no_key = True

    def _shows_fingerprint(self, request: HttpRequest, obj: Any) -> bool:
        return obj is not None and self.has_change_permission(request, obj)

    def render_change_form(
        self, request: HttpRequest, context: dict[str, Any], *args: Any, **kwargs: Any
    ) -> HttpResponse:
        """Add the hidden fingerprint as a last line of the form of a change.

        The line is added here, not in ``get_fieldsets()``, so that a host
        subclass with its own ``get_fieldsets()`` or ``fields`` still shows the
        input once.
        """
        page = context["adminform"]
        if PAGE_FINGERPRINT in page.form.fields and (
            PAGE_FINGERPRINT not in flatten_fieldsets(page.fieldsets)
        ):
            *rest, (title, options) = page.fieldsets
            fields = [*options["fields"], PAGE_FINGERPRINT]
            page.fieldsets = [*rest, (title, {**options, "fields": fields})]
        return super().render_change_form(request, context, *args, **kwargs)

    def get_form(self, request: HttpRequest, obj: Any = None, **kwargs: Any) -> Any:
        """Give the form of a change the field of the fingerprint."""
        if self._shows_fingerprint(request, obj):
            base = kwargs.get("form", self.form)
            kwargs["form"] = type(base.__name__, (_PageFingerprintForm, base), {})
        return super().get_form(request, obj, **kwargs)

    def changeform_view(
        self,
        request: HttpRequest,
        object_id: str | None = None,
        form_url: str = "",
        extra_context: dict[str, Any] | None = None,
    ) -> HttpResponse:
        """Lock the row at the start of a POST, then show or save the page."""
        to_field = request.POST.get(TO_FIELD_VAR, request.GET.get(TO_FIELD_VAR))
        if (
            request.method != "POST"
            or object_id is None
            or not self.has_change_permission(request)
            or (to_field and not self.to_field_allowed(request, to_field))
        ):
            return super().changeform_view(request, object_id, form_url, extra_context)
        try:
            with transaction.atomic(using=router.db_for_write(self.model)):
                try:
                    self._lock_row(object_id, to_field)
                except (ValidationError, ValueError):
                    return self._row_is_gone(request, object_id)
                return super().changeform_view(
                    request, object_id, form_url, extra_context
                )
        except self.model.DoesNotExist:
            return self._row_is_gone(request, object_id)

    def _lock_row(self, object_id: str, to_field: str | None) -> None:
        """Lock the row by its key, on the base manager.

        A host can annotate ``get_queryset()``, and PostgreSQL refuses a lock on
        a query with ``GROUP BY``.

        Raises:
            DoesNotExist: When no row is left.
            ValidationError: When ``object_id`` is no value of the key; so can
                ``ValueError``. Only this call is caught for them, not the page.
        """
        opts = self.model._meta
        field = opts.pk if to_field is None else opts.get_field(to_field)
        self.model._base_manager.select_for_update(no_key=self.lock_no_key).get(
            **{field.name: field.to_python(unquote(object_id))}
        )


class OneListChangeAdmin(admin.ModelAdmin):
    """Save the many-to-many fields of a page as one change of the agent lists.

    The form writes each field with ``set()``, which removes before it adds,
    and the fields one after the other, so a requester who moves from one
    entry of a list to another would lose their open calls at the removal.
    ``one_change()`` checks the lists once, after the last field. The
    page of the agents uses it, and so can the page of the users of a host,
    which changes the groups of a person: the records of the persons added to or
    removed from a group, and of the superuser and active flags,
    then hold the person who saved the page. The flags are saved by
    ``save_model()``, before the groups, so both methods name the person.
    """

    def save_model(
        self, request: HttpRequest, obj: Any, form: Any, change: bool
    ) -> None:
        """Save the object, with the person who saves named for its records."""
        with acting_as(request.user):
            super().save_model(request, obj, form, change)

    def save_related(
        self, request: HttpRequest, form: Any, formsets: Any, change: bool
    ) -> None:
        """Save the fields and the inlines, then refuse the calls outside the lists."""
        with acting_as(request.user), one_change():
            super().save_related(request, form, formsets, change)


class _ReadOnlyAdmin(ShownNamesAdmin):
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


class _KindFilter(ShownRelatedFilter):
    """Filter by kind, in visible form, with the empty choice "No kind"."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.empty_value_display = _("No kind")


# A holder with no admin of its own counts as viewed by a person who may view the
# model that it belongs to, and its rows show on the list of that model, under
# the prefix of the lookup.
_VIEWED_THROUGH = {WaitingRuleText: (Rule, "waiting__")}


class _NamesHoldersAdmin(ShownNamesAdmin):
    """Names what holds an object that rows protect, on its delete page.

    The delete view of Django lists each protected row whose admin refuses the
    delete as a missing permission: the admins of calls, sessions, tools and rule
    versions refuse every delete, so a superuser read that the account lacked a
    permission that nobody has. Here the page names each type of row that holds
    the object, with its number counted in the database, and loads no row. A type
    that the person may view links to its list, filtered on the object; another
    type shows its number only. An object that nothing holds gets the page of
    Django, with its missing permissions. The delete page passes one object, and
    the admins that use this class have no bulk action.
    """

    def get_deleted_objects(
        self, objs: Any, request: HttpRequest
    ) -> tuple[list[Any], dict[str, int], set[str], list[Any]]:
        """Return the holders as the protected list, or what Django returns."""
        (obj,) = objs
        holders = []
        for relation in obj._meta.get_fields(include_hidden=True):
            if not (
                relation.auto_created
                and not relation.concrete
                and (relation.one_to_many or relation.one_to_one)
                and relation.on_delete is models.PROTECT
            ):
                continue
            holder = relation.related_model
            field = relation.field.name
            number = holder._default_manager.filter(**{field: obj}).count()
            if number:
                holders.append(self._holder_line(request, holder, field, obj, number))
        if not holders:
            return super().get_deleted_objects(objs, request)
        return [], {}, set(), holders

    def _holder_line(
        self,
        request: HttpRequest,
        holder: type[models.Model],
        field: str,
        obj: models.Model,
        number: int,
    ) -> SafeString:
        """Return "Type: number", a link to the filtered list if the person may view it."""
        label = capfirst(holder._meta.verbose_name_plural)
        line = gettext("{label}: {number}").format(label=label, number=number)
        viewed, prefix = _VIEWED_THROUGH.get(holder, (holder, ""))
        if not (
            self.admin_site.is_registered(viewed)
            and self.admin_site.get_model_admin(viewed).has_view_permission(request)
        ):
            return format_html("{}", line)
        opts = viewed._meta
        url = reverse(
            f"{self.admin_site.name}:{opts.app_label}_{opts.model_name}_changelist"
        )
        query = urlencode({f"{prefix}{field}__id__exact": obj.pk})
        return format_html('<a href="{}?{}">{}</a>', url, query, line)
