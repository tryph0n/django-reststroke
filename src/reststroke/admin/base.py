from typing import Any

from django.contrib import admin
from django.db import models
from django.http import HttpRequest, HttpResponse
from django.utils.html import format_html
from django.utils.safestring import SafeString

from reststroke.agent_lists import one_change
from reststroke.pages.reasons import reason_label
from reststroke.right_entries import acting_as


def _coded_label(code: str) -> SafeString | str:
    """Return the label of a stored code, with the code as its tooltip.

    The tooltip lets a developer find the code that the log and the gate show.
    A code with no label shows as itself, with no tooltip.
    """
    label = reason_label(code)
    if label == code:
        return code
    return format_html('<span title="{}">{}</span>', code, label)


class LockedChangeAdmin(admin.ModelAdmin):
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
