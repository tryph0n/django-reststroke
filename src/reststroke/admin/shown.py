"""The base of the admins: no page writes a hidden character as it is (#302).

A tool server, the gate, the program of an agent, the team and the host write
names that can hold a control, format or bidirectional character, which changes
the order of a text or hides a part of it. A model keeps its raw text, because
other code reads it (``str(tool)`` is a key of the settings), so the pages of
the admin show a visible form instead, with ``show_hidden()``.

Each admin of reststroke lists the fields that hold a name in ``shown_fields``.
The admins of the host that inherit the public classes of reststroke are not
changed: they keep the fields that they show.
"""

from collections.abc import Iterator
from typing import Any

from django.contrib import admin
from django.contrib.admin.utils import quote, unquote
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.db import models
from django.http import HttpRequest, HttpResponse
from django.urls import NoReverseMatch, URLPattern, reverse
from django.utils.html import escape, format_html
from django.utils.safestring import SafeData, SafeString
from django.utils.text import capfirst
from django.utils.translation import gettext_lazy as _

from reststroke.pages.sign_in_bound import (
    admin_sign_in_bound,
    sign_in_allowed_for_page,
)
from reststroke.sign_in_ways import mark_checks_sign_in
from reststroke.utils.characters import show_hidden


def shown_label(obj: Any) -> str:
    """Return the text of an object, with its hidden characters as visible escapes.

    A user comes through ``get_username()``, because the host sets its own user
    model and its text.
    """
    if isinstance(obj, get_user_model()):
        return show_hidden(obj.get_username())
    return show_hidden(str(obj))


def shown_name(name: str, link: bool = False) -> str:
    """Return the name of the display that ``ShownNames`` makes for a field.

    ``link`` asks for the display of a related object that links to its page,
    for a read-only field.
    """
    return f"safe_link_{name}" if link else f"safe_{name}"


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


class _ShownUser:
    """A user whose name and full name show their hidden characters."""

    def __init__(self, user: Any) -> None:
        self._user = user

    def __getattr__(self, name: str) -> Any:
        value = getattr(self._user, name)
        if name in ("get_username", "get_full_name"):
            return lambda: show_hidden(value())
        return value


class _ShownEntry:
    """A log entry of the admin whose user shows its hidden characters."""

    def __init__(self, entry: Any) -> None:
        self._entry = entry

    def __getattr__(self, name: str) -> Any:
        return getattr(self._entry, name)

    @property
    def user(self) -> _ShownUser:
        """Return the user of the entry, in visible form."""
        return _ShownUser(self._entry.user)


class _ShownEntries:
    """The page of log entries of a history page, with each user in visible form.

    The template of Django writes the name of each user as it is. It is not
    copied here, so that its words keep their translation.
    """

    def __init__(self, entries: Any) -> None:
        self._entries = entries

    def __getattr__(self, name: str) -> Any:
        return getattr(self._entries, name)

    def __iter__(self) -> Iterator[_ShownEntry]:
        return (_ShownEntry(entry) for entry in self._entries)

    def __len__(self) -> int:
        return len(self._entries)


def _shown_in(value: Any) -> Any:
    """Return ``value`` with each hidden character shown, in nested lists.

    A safe text stays safe: the escapes add no markup.
    """
    if isinstance(value, str):
        text = show_hidden(value)
        return SafeString(text) if isinstance(value, SafeData) else text
    if isinstance(value, list | tuple):
        return [_shown_in(item) for item in value]
    return value


def with_shown_labels(formfield: Any) -> Any:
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

    ``shown_fields`` lists the fields that hold a name: a text that a person
    typed or that a program sent, or a foreign key or a many-to-many field
    whose objects show such a text. Each one gets a display with the visible
    form, and a foreign key a second one that links to its object, for a
    read-only field of a form. A read-only name, and a list column, take the
    display by their plain name. The select fields of a form on a listed name
    label each object with its visible form.
    """

    shown_fields: tuple[str, ...] = ()

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        for name in self.shown_fields:
            field = self.model._meta.get_field(name)
            if field.many_to_many:
                setattr(self, shown_name(name), self._many_display(field))
                continue
            setattr(self, shown_name(name), self._field_display(field, link=False))
            if field.is_relation:
                setattr(
                    self, shown_name(name, link=True), self._field_display(field, True)
                )

    def _link(self, obj: models.Model, label: str) -> SafeString | str:
        """Return the label as a link to the page of the object, when it has one."""
        opts = obj._meta
        try:
            url = reverse(
                f"{self.admin_site.name}:{opts.app_label}_{opts.model_name}_change",
                args=[quote(obj.pk)],
            )
        except NoReverseMatch:
            return label
        return format_html('<a href="{}">{}</a>', url, label)

    def _field_display(self, field: Any, link: bool) -> Any:
        """Return the display of a field: its value, hidden characters shown."""

        @admin.display(description=capfirst(field.verbose_name), ordering=field.name)
        def display(obj: models.Model) -> SafeString | str:
            value = getattr(obj, field.name)
            if value is None:
                return str(self.get_empty_value_display())
            if not field.is_relation:
                return show_hidden(value)
            label = shown_label(value)
            return self._link(value, label) if link else label

        return display

    def _many_display(self, field: Any) -> Any:
        """Return the display of a many-to-many field: each object in visible form."""

        @admin.display(description=capfirst(field.verbose_name))
        def display(obj: models.Model) -> str:
            items = getattr(obj, field.name).all()
            return ", ".join(shown_label(item) for item in items)

        return display

    def shown(self, name: Any, link: bool = False) -> Any:
        """Return the name of the display of a field, or ``name`` when it has none.

        With ``link``, a related object gets the display that links to it.
        """
        if not isinstance(name, str):
            return name
        for candidate in (shown_name(name, link), shown_name(name)):
            if hasattr(self, candidate):
                return candidate
        return name

    def get_readonly_fields(self, request: HttpRequest, obj: Any = None) -> Any:
        """Take the visible form, with its link, for each read-only name."""
        return [
            self.shown(name, link=True)
            for name in super().get_readonly_fields(request, obj)
        ]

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
            shown = self.shown(name, link=True)
            return shown if all_readonly or shown in readonly else name

        return [
            (title, {**options, "fields": [one(name) for name in options["fields"]]})
            for title, options in super().get_fieldsets(request, obj)
        ]

    def formfield_for_foreignkey(
        self, db_field: Any, request: HttpRequest, **kwargs: Any
    ) -> Any:
        """Label each choice of a listed foreign key with its visible form."""
        formfield = super().formfield_for_foreignkey(db_field, request, **kwargs)
        return self._labelled(db_field, formfield)

    def formfield_for_manytomany(
        self, db_field: Any, request: HttpRequest, **kwargs: Any
    ) -> Any:
        """Label each choice of a listed many-to-many field with its visible form."""
        formfield = super().formfield_for_manytomany(db_field, request, **kwargs)
        return self._labelled(db_field, formfield)

    def _labelled(self, db_field: Any, formfield: Any) -> Any:
        """Give the choices of the field their visible form when the field is listed."""
        return (
            with_shown_labels(formfield)
            if db_field.name in self.shown_fields
            else formfield
        )


class ShownNamesInline(ShownNames, admin.TabularInline):
    """A table on the page of an object, with the visible form of the names."""


class ShownNamesAdmin(ShownNames, admin.ModelAdmin):
    """The base of each admin of reststroke.

    On top of ``ShownNames``, it gives the visible form to what Django builds
    from ``str(obj)``: the title, the subtitle and the breadcrumb of the change,
    history and delete pages, the list of what a delete removes, the messages
    of a save and a delete, and the text that the log of the admin stores for an
    object. Each listed name that is a list column, and each list filter on
    one, shows the visible form.

    It also binds each page to the sign-in ways that the host names
    (``sign_in_allowed()``): a session that the admin site lets in, from a way
    that is not allowed, gets the 403 of ``sign_in_refused()`` on each URL,
    before the view reads the object; a person whom the site does not let in
    gets the admin login, as on the other admin pages. A barred session sees no
    model of reststroke in the index, the menu, the page of the app and the
    autocomplete. A subclass keeps the bound. A URL whose view checks the way
    itself, because its POST must reach ``decide()``, is named in
    ``sign_in_checked_in_view``. With the recipe of step 6,
    ``sign_in_allowed_in_admin()`` lets a session of another way through the
    admin site to these URLs, so each view named there must check the way on
    every path.
    """

    sign_in_checked_in_view: frozenset[str] = frozenset()

    @property
    def urls(self) -> list[URLPattern]:
        """Return the URLs of the model admin, each one bound to the sign-in ways.

        Raises:
            ImproperlyConfigured: ``get_urls()`` holds an entry that is not a
                ``path()``: the views of an ``include()`` would stay outside
                the bound.
        """
        bound = []
        for pattern in self.get_urls():
            if not isinstance(pattern, URLPattern):
                raise ImproperlyConfigured(
                    "get_urls() of a reststroke model admin must return path() "
                    "entries: an include() would leave its views outside the "
                    "sign-in bound."
                )
            if pattern.name in self.sign_in_checked_in_view:
                mark_checks_sign_in(pattern.callback)
            bound.append(
                pattern
                if pattern.name in self.sign_in_checked_in_view
                else URLPattern(
                    pattern.pattern,
                    admin_sign_in_bound(pattern.callback, self.admin_site),
                    pattern.default_args,
                    pattern.name,
                )
            )
        return bound

    def has_module_permission(self, request: HttpRequest) -> bool:
        """Show the model in the index and the menu to an allowed sign-in way only."""
        return sign_in_allowed_for_page(request) and super().has_module_permission(
            request
        )

    def has_view_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        """Give the view permission, and the autocomplete, to an allowed way only."""
        return sign_in_allowed_for_page(request) and super().has_view_permission(
            request, obj
        )

    def _all_read_only(self, request: HttpRequest, obj: Any) -> bool:
        """Say whether a person who may not change the object sees every field read-only."""
        return obj is not None and not self.has_change_permission(request, obj)

    def get_list_display(self, request: HttpRequest) -> Any:
        """Show each column that is a listed name in its visible form."""
        return [self.shown(name) for name in super().get_list_display(request)]

    def get_list_filter(self, request: HttpRequest) -> Any:
        """Filter a listed name or related object with the visible form of each choice."""
        filters = []
        for item in super().get_list_filter(request):
            if isinstance(item, str) and item in self.shown_fields:
                field = self.model._meta.get_field(item)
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
        response = super().history_view(request, object_id, extra_context)
        context = getattr(response, "context_data", None)
        if context is not None and "action_list" in context:
            context["action_list"] = _ShownEntries(context["action_list"])
        return response

    def render_delete_form(
        self, request: HttpRequest, context: dict[str, Any]
    ) -> HttpResponse:
        """Name the object in its visible form on the delete page.

        The template of Django writes ``escaped_object`` in the three texts of
        the page, and ``object`` only in the breadcrumb.
        """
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

    def _saved(self, request: HttpRequest, obj: Any) -> None:
        """Remember the object that the message of the save names."""
        request._reststroke_saved = obj

    def response_add(
        self, request: HttpRequest, obj: Any, post_url_continue: str | None = None
    ) -> HttpResponse:
        """Name the object in its visible form in the message of the addition."""
        self._saved(request, obj)
        return super().response_add(request, obj, post_url_continue)

    def response_change(self, request: HttpRequest, obj: Any) -> HttpResponse:
        """Name the object in its visible form in the message of the change."""
        self._saved(request, obj)
        return super().response_change(request, obj)

    def response_delete(
        self, request: HttpRequest, obj_display: str, obj_id: Any
    ) -> HttpResponse:
        """Name the object in its visible form in the message of the delete."""
        return super().response_delete(request, show_hidden(obj_display), obj_id)

    def message_user(
        self, request: HttpRequest, message: Any, *args: Any, **kwargs: Any
    ) -> None:
        """Write the object that a save names in its visible form.

        Only the text of the object is replaced: the words around it are
        translated and can hold characters that are not to be escaped.
        """
        obj = getattr(request, "_reststroke_saved", None)
        if obj is not None and isinstance(message, SafeData):
            raw = escape(str(obj))
            visible = escape(shown_label(obj))
            if raw and raw != visible:
                message = SafeString(message.replace(raw, visible))
        super().message_user(request, message, *args, **kwargs)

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
