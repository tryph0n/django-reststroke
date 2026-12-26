from typing import Any

from django import forms
from django.contrib import admin
from django.db.models import QuerySet
from django.http import HttpRequest

from reststroke.admin.base import LockedChangeAdmin
from reststroke.models import NotificationChoice
from reststroke.pages.notification_choice import (
    chosen_events,
    event_boxes,
    initial_boxes,
)
from reststroke.pages.sign_in_bound import sign_in_allowed_for_page
from reststroke.rights import persons_with_choices_for


class NotificationChoiceAdminForm(forms.ModelForm):
    """The choice of one person with a box for each event, as the inbox form has.

    A new row ticks the default events; a stored row ticks its own. ``save()``
    keeps no list when "every event" is ticked, as ``NotificationChoiceForm``.
    """

    class Meta:
        model = NotificationChoice
        fields = ("person", "every_event")

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        stored = self.instance if self.instance.pk is not None else None
        boxes = event_boxes()
        self.fields.update(boxes)
        self._names = list(boxes)
        self.initial.update(initial_boxes(stored))

    def save(self, commit: bool = True) -> NotificationChoice:
        """Set the list of the ticked boxes, empty with "every event", and save."""
        self.instance.events = chosen_events(
            self.cleaned_data["every_event"],
            {name: self.cleaned_data[name] for name in self._names},
        )
        return super().save(commit)


@admin.register(NotificationChoice)
class NotificationChoiceAdmin(LockedChangeAdmin):
    """Each active staff person sets the choices that ``persons_with_choices_for()`` gives them.

    The rule ``persons_with_choices_for()`` says for whom a reader answers, and
    the model permissions do not, so every permission method follows the rule
    and ignores them: nobody sees, opens, adds, changes or removes the choice of
    a person that the rule does not give, with any permission. The rows come
    from ``get_queryset()``, and the person field of the add page from the same
    rule, so a request that names another person finds no row and no choice.
    """

    shown_fields = ("person",)

    form = NotificationChoiceAdminForm
    list_display = ("person", "every_event")
    ordering = ("person",)

    def get_queryset(self, request: HttpRequest) -> QuerySet[NotificationChoice]:
        """Return the rows of the persons that the rule gives the reader."""
        return (
            super()
            .get_queryset(request)
            .filter(person__in=persons_with_choices_for(request.user))
        )

    def formfield_for_foreignkey(
        self, db_field: Any, request: HttpRequest, **kwargs: Any
    ) -> Any:
        """Offer only the persons that the rule gives the reader."""
        if db_field.name == "person":
            kwargs["queryset"] = persons_with_choices_for(request.user)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_changeform_initial_data(self, request: HttpRequest) -> dict[str, Any]:
        """Start the add page on the reader, who sets their own choice first."""
        return {"person": request.user.pk} | super().get_changeform_initial_data(
            request
        )

    def has_module_permission(self, request: HttpRequest) -> bool:
        """Show the page on the index to each active staff person."""
        return sign_in_allowed_for_page(request) and (
            request.user.is_active and request.user.is_staff
        )

    def has_view_permission(
        self, request: HttpRequest, obj: NotificationChoice | None = None
    ) -> bool:
        """Follow ``persons_with_choices_for()``, not the model permissions."""
        return sign_in_allowed_for_page(request) and self._may(request, obj)

    def has_add_permission(self, request: HttpRequest) -> bool:
        """Follow ``persons_with_choices_for()``, not the model permissions."""
        return self._may(request, None)

    def has_change_permission(
        self, request: HttpRequest, obj: NotificationChoice | None = None
    ) -> bool:
        """Follow ``persons_with_choices_for()``, not the model permissions."""
        return self._may(request, obj)

    def has_delete_permission(
        self, request: HttpRequest, obj: NotificationChoice | None = None
    ) -> bool:
        """Follow ``persons_with_choices_for()``, not the model permissions."""
        return self._may(request, obj)

    def _may(self, request: HttpRequest, obj: NotificationChoice | None) -> bool:
        """Say whether the reader may act, on the row ``obj`` when one is given."""
        if not (request.user.is_active and request.user.is_staff):
            return False
        if obj is None:
            return True
        return persons_with_choices_for(request.user).filter(pk=obj.person_id).exists()
