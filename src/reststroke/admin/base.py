from typing import Any

from django.contrib import admin
from django.db import models
from django.http import HttpRequest, HttpResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.functional import lazy
from django.utils.html import format_html
from django.utils.http import urlencode
from django.utils.safestring import SafeString
from django.utils.text import capfirst, format_lazy
from django.utils.translation import gettext_lazy as _

from reststroke.admin.shown import ShownNamesAdmin, ShownRelatedFilter
from reststroke.agent_lists import one_change
from reststroke.models import Rule, WaitingRuleText
from reststroke.pages.reasons import reason_label
from reststroke.right_entries import acting_as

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


def _coded_label(code: str) -> SafeString | str:
    """Return the label of a stored code, with the code as its tooltip.

    The tooltip lets a developer find the code that the log and the gate show.
    A code with no label shows as itself, with no tooltip.
    """
    label = reason_label(code)
    if label == code:
        return code
    return format_html('<span title="{}">{}</span>', code, label)


class LockedChangeAdmin(ShownNamesAdmin):
    """Store nothing, and say so, when a save finds that a delete removed the row.

    The default ``save_model()`` of Django runs an ``UPDATE`` and, when that
    finds no row, an ``INSERT``: a delete that commits between the read of the
    page and its save would be undone, and the page would show its success
    message (#551). On a change, ``save_model()`` first locks the row and raises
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
            return self._get_obj_does_not_exist_redirect(
                request, self.model._meta, object_id
            )


class OneListChangeAdmin(admin.ModelAdmin):
    """Save the many-to-many fields of a page as one change of the agent lists.

    The form writes each field with ``set()``, which removes before it adds,
    and the fields one after the other, so a requester who moves from one
    entry of a list to another would lose their open calls at the removal
    (#267). ``one_change()`` checks the lists once, after the last field. The
    page of the agents uses it, and so can the page of the users of a host,
    which changes the groups of a person: the records of the persons added to or
    removed from a group (#472), and of the superuser and active flags (#473),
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
    """Names what holds an object that rows protect, on its delete page (#458).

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
        viewed, prefix = _VIEWED_THROUGH.get(holder, (holder, ""))
        if not (
            self.admin_site.is_registered(viewed)
            and self.admin_site.get_model_admin(viewed).has_view_permission(request)
        ):
            return format_html("{}: {}", label, number)
        opts = viewed._meta
        url = reverse(
            f"{self.admin_site.name}:{opts.app_label}_{opts.model_name}_changelist"
        )
        query = urlencode({f"{prefix}{field}__id__exact": obj.pk})
        return format_html('<a href="{}?{}">{}: {}</a>', url, query, label, number)
