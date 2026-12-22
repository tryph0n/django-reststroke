"""The base of the admins: no page writes a hidden character as it is (#302).

A tool server, the gate, the program of an agent, the team and the host write
names that can hold a control, format or bidirectional character, which changes
the order of a text or hides a part of it. A model keeps its raw text, because
other code reads it (``str(tool)`` is a key of the settings), so the pages of
the admin show a visible form instead, with ``show_hidden()``.
"""

from collections.abc import Iterator
from typing import Any

from django.contrib import admin, messages
from django.contrib.admin.utils import unquote
from django.contrib.auth import get_user_model
from django.core.exceptions import FieldDoesNotExist
from django.db import models
from django.http import HttpRequest, HttpResponse
from django.utils.safestring import SafeData, SafeString
from django.utils.text import capfirst
from django.utils.translation import gettext_lazy as _

from reststroke.utils.characters import show_hidden


def shown_label(obj: Any) -> str:
    """Return the text of an object, with its hidden characters as visible escapes.

    A user comes through ``get_username()``, because the host sets its own user
    model and its text.
    """
    if isinstance(obj, get_user_model()):
        return show_hidden(obj.get_username())
    return show_hidden(str(obj))


def shown_name(name: str) -> str:
    """Return the name of the display that ``ShownNames`` makes for a field.

    ``__str__`` gives the display of the whole object.
    """
    return "safe_label" if name == "__str__" else f"safe_{name}"


class _Shown:
    """An object whose text shows its hidden characters; the rest passes through.

    The admin of Django writes ``str(obj)`` in the breadcrumb, the title and
    the log. Giving it this object makes it write the visible form.
    """

    def __init__(self, obj: Any) -> None:
        self._obj = obj

    def __getattr__(self, name: str) -> Any:
        return getattr(self._obj, name)

    def __str__(self) -> str:
        return shown_label(self._obj)


def _is_name_field(field: Any) -> bool:
    """Say whether an admin shows the field as a name: a text or an object.

    A character field with no fixed choices holds a text that a person typed or
    that a program sent. A foreign key shows the text of its object.
    """
    if isinstance(field, models.ForeignKey):
        return True
    return isinstance(field, models.CharField) and not field.choices


def _shown_in(value: Any) -> Any:
    """Return ``value`` with the hidden characters of each text shown, in lists."""
    if isinstance(value, SafeData):
        return SafeString(show_hidden(str(value)))
    if isinstance(value, str):
        return show_hidden(value)
    if isinstance(value, list | tuple):
        return [_shown_in(item) for item in value]
    return value


def _with_shown_labels(formfield: Any) -> Any:
    """Make the choices of a select field write the visible form of each object."""
    if formfield is not None and hasattr(formfield, "label_from_instance"):
        formfield.label_from_instance = shown_label
    return formfield


class ShownRelatedFilter(admin.RelatedFieldListFilter):
    """Filter by a related object, each choice with its hidden characters shown."""

    def field_choices(self, field: Any, request: HttpRequest, model_admin: Any) -> Any:
        """Return the choices with the visible form of each related object."""
        choices = super().field_choices(field, request, model_admin)
        objects = field.remote_field.model._default_manager.in_bulk(
            [pk for pk, _label in choices]
        )
        return [(pk, shown_label(objects[pk])) for pk, _label in choices]


class ShownValuesFilter(admin.AllValuesFieldListFilter):
    """Filter by a stored text, each choice with its hidden characters shown."""

    def choices(self, changelist: Any) -> Iterator[dict[str, Any]]:
        """Return the choices with the visible form of each stored text."""
        for choice in super().choices(changelist):
            yield {**choice, "display": show_hidden(str(choice["display"]))}


class ShownNames:
    """Give an admin or an inline the visible form of the names of its model.

    Each character field with no fixed choices and each foreign key of the
    model gets a display with the visible form, and ``__str__`` one for the
    whole object. A read-only name, and a read-only field of the form, take the
    display by their plain name. The select fields of a form label each object
    with its visible form.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        for field in self.model._meta.concrete_fields:
            if _is_name_field(field):
                setattr(self, shown_name(field.name), self._field_display(field))
        setattr(self, shown_name("__str__"), self._object_display())

    def _field_display(self, field: Any) -> Any:
        """Return the display of a field: its value, hidden characters shown."""

        @admin.display(description=capfirst(field.verbose_name), ordering=field.name)
        def display(obj: models.Model) -> str:
            value = getattr(obj, field.name)
            if value is None:
                return str(self.get_empty_value_display())
            return shown_label(value) if field.is_relation else show_hidden(value)

        return display

    @staticmethod
    def _object_display() -> Any:
        """Return the display of the whole object."""

        @admin.display(description=_("object"))
        def display(obj: models.Model) -> str:
            return shown_label(obj)

        return display

    def shown(self, name: Any) -> Any:
        """Return the name of the display of a field, or ``name`` when it has none."""
        if isinstance(name, str) and (
            name == "__str__" or hasattr(self, shown_name(name))
        ):
            return shown_name(name)
        return name

    def get_readonly_fields(self, request: HttpRequest, obj: Any = None) -> Any:
        """Take the visible form for each read-only name that has one."""
        return [self.shown(name) for name in super().get_readonly_fields(request, obj)]

    def _all_read_only(self, request: HttpRequest, obj: Any) -> bool:
        """Say whether the page shows every field read-only."""
        return False

    def get_fieldsets(self, request: HttpRequest, obj: Any = None) -> Any:
        """Name the visible form in place of each field that the page shows read-only."""
        readonly = set(self.get_readonly_fields(request, obj))
        all_readonly = self._all_read_only(request, obj)

        def one(name: Any) -> Any:
            if isinstance(name, list | tuple):
                return tuple(one(item) for item in name)
            shown = self.shown(name)
            return shown if all_readonly or shown in readonly else name

        return [
            (title, {**options, "fields": [one(name) for name in options["fields"]]})
            for title, options in super().get_fieldsets(request, obj)
        ]

    def formfield_for_foreignkey(
        self, db_field: Any, request: HttpRequest, **kwargs: Any
    ) -> Any:
        """Label each choice of a foreign key with its visible form."""
        return _with_shown_labels(
            super().formfield_for_foreignkey(db_field, request, **kwargs)
        )

    def formfield_for_manytomany(
        self, db_field: Any, request: HttpRequest, **kwargs: Any
    ) -> Any:
        """Label each choice of a many-to-many field with its visible form."""
        return _with_shown_labels(
            super().formfield_for_manytomany(db_field, request, **kwargs)
        )


class ShownNamesInline(ShownNames, admin.TabularInline):
    """A table on the page of an object, with the visible form of the names."""


class ShownNamesAdmin(ShownNames, admin.ModelAdmin):
    """The base of each admin of reststroke.

    On top of ``ShownNames``, it gives the visible form to what Django builds
    from ``str(obj)``: the title, the subtitle and the breadcrumb of the change,
    history and delete pages, the list of what a delete removes, the messages,
    and the text that the log of the admin stores for an object. Each list
    column that is a name, and each list filter on a name, shows the visible
    form.
    """

    def _field(self, name: Any) -> Any:
        """Return the model field that a plain name gives, or None."""
        if not isinstance(name, str) or "__" in name:
            return None
        try:
            return self.model._meta.get_field(name)
        except FieldDoesNotExist:
            return None

    def _all_read_only(self, request: HttpRequest, obj: Any) -> bool:
        """Say whether a person who may not change the object sees every field read-only."""
        return obj is not None and not self.has_change_permission(request, obj)

    def get_list_display(self, request: HttpRequest) -> Any:
        """Show each column that is a name in its visible form."""
        return [self.shown(name) for name in super().get_list_display(request)]

    def get_list_filter(self, request: HttpRequest) -> Any:
        """Filter a name or a related object with the visible form of each choice."""
        filters = []
        for item in super().get_list_filter(request):
            field = self._field(item)
            if field is not None and _is_name_field(field):
                item = (
                    item,
                    ShownRelatedFilter if field.is_relation else ShownValuesFilter,
                )
            filters.append(item)
        return filters

    def render_change_form(
        self,
        request: HttpRequest,
        context: dict[str, Any],
        add: bool = False,
        change: bool = False,
        form_url: str = "",
        obj: Any = None,
    ) -> HttpResponse:
        """Name the object in its visible form in the title and the breadcrumb."""
        if obj is not None:
            context["original"] = _Shown(obj)
            context["subtitle"] = shown_label(obj)
        return super().render_change_form(request, context, add, change, form_url, obj)

    def history_view(
        self,
        request: HttpRequest,
        object_id: str,
        extra_context: dict[str, Any] | None = None,
    ) -> HttpResponse:
        """Name the object in its visible form in the title and the breadcrumb."""
        obj = self.get_object(request, unquote(object_id))
        if obj is not None and self.has_view_or_change_permission(request, obj):
            label = shown_label(obj)
            extra_context = {
                "object": _Shown(obj),
                "title": _("Change history: %s") % label,
                **(extra_context or {}),
            }
        return super().history_view(request, object_id, extra_context)

    def render_delete_form(
        self, request: HttpRequest, context: dict[str, Any]
    ) -> HttpResponse:
        """Name the object in its visible form on the delete page."""
        if context.get("object") is not None:
            context["escaped_object"] = shown_label(context["object"])
            context["object"] = _Shown(context["object"])
        return super().render_delete_form(request, context)

    def get_deleted_objects(self, objs: Any, request: HttpRequest) -> Any:
        """List what a delete removes, or what protects it, in the visible form."""
        to_delete, model_count, perms_needed, protected = super().get_deleted_objects(
            objs, request
        )
        return _shown_in(to_delete), model_count, perms_needed, _shown_in(protected)

    def message_user(
        self,
        request: HttpRequest,
        message: Any,
        level: int | str = messages.INFO,
        extra_tags: str = "",
        fail_silently: bool = False,
    ) -> None:
        """Show the message in the visible form: it names the object that was saved."""
        super().message_user(
            request, _shown_in(message), level, extra_tags, fail_silently
        )

    def log_addition(self, request: HttpRequest, obj: Any, message: Any) -> Any:
        """Log with the visible form of the object."""
        return super().log_addition(request, _Shown(obj), message)

    def log_change(self, request: HttpRequest, obj: Any, message: Any) -> Any:
        """Log with the visible form of the object."""
        return super().log_change(request, _Shown(obj), message)

    def log_deletions(self, request: HttpRequest, queryset: Any) -> Any:
        """Log with the visible form of each object."""
        return super().log_deletions(request, [_Shown(obj) for obj in queryset])

    def action_checkbox(self, obj: Any) -> Any:
        """Label the checkbox of a row with the visible form of the object."""
        return super().action_checkbox(_Shown(obj))
