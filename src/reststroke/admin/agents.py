from typing import Any

from django.contrib import admin
from django.contrib.admin.utils import unquote
from django.core.exceptions import PermissionDenied
from django.forms import ModelForm
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import URLPattern, path, reverse
from django.utils.html import format_html
from django.utils.safestring import SafeString
from django.utils.translation import gettext_lazy as _
from django.views.decorators.debug import sensitive_variables

from reststroke.admin.base import (
    LockedChangeAdmin,
    OneListChangeAdmin,
    _NamesHoldersAdmin,
    _ReadOnlyAdmin,
)
from reststroke.agent_entries import save_agent
from reststroke.models import (
    Agent,
    AgentSession,
    AgentStateEntry,
)
from reststroke.utils.characters import show_hidden


@admin.register(Agent)
class AgentAdmin(_NamesHoldersAdmin, LockedChangeAdmin, OneListChangeAdmin):
    """Adds the agents, disables them, makes their keys and sets their requesters.

    The page of a new key shows the key once: reststroke keeps only its hash,
    so no page shows it again. The standard model permissions control who does
    this; making a key needs the change permission. The lists of persons and
    groups are the requesters for whom the agent may act (#152): an agent with
    no list makes no call. The purpose and the contact group say what the agent
    is for and whom to ask (#443): the add form requires the purpose, but the
    change form does not, so that a disable never waits for a text. A save that
    changes the active flag writes a record of the stop or the restart, with
    the person who acted (#471). A save that finds that a delete removed the
    agent stores nothing and gives the answer of Django for a missing object
    (#550): ``save_agent()`` raises ``Agent.DoesNotExist`` and
    ``LockedChangeAdmin`` catches it.
    """

    actions = None
    fields = (
        "name",
        "purpose",
        "contact",
        "is_active",
        "requesters",
        "requester_groups",
        "key",
    )
    filter_horizontal = ("requesters", "requester_groups")
    readonly_fields = ("key",)
    list_display = ("name", "is_active", "created_at")
    list_filter = ("is_active",)

    def get_readonly_fields(
        self, request: HttpRequest, obj: Agent | None = None
    ) -> list[str]:
        """Show a name that holds a hidden character as read-only, in visible form.

        The input of the form would write the raw character in the page, and a
        save would store the escape as the new name. Such a name cannot be
        changed here.
        """
        fields = super().get_readonly_fields(request, obj)
        if obj is not None and show_hidden(obj.name) != obj.name:
            return [*fields, self.shown("name")]
        return fields

    def get_form(
        self, request: HttpRequest, obj: Agent | None = None, **kwargs: Any
    ) -> type[ModelForm]:
        """Require the purpose when the agent is added."""
        form = super().get_form(request, obj, **kwargs)
        if obj is None:
            form.base_fields["purpose"].required = True
        return form

    def save_model(
        self, request: HttpRequest, obj: Agent, form: ModelForm, change: bool
    ) -> None:
        """Save the agent through ``save_agent()``, which records a stop or restart."""
        save_agent(obj, request.user)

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
            "agent_name": show_hidden(agent.name),
        }
        if request.method == "POST":
            key = agent.make_key()
            self.log_change(request, agent, [{"changed": {"fields": ["key"]}}])
            context["key"] = key
        return render(request, "admin/reststroke/agent/key.html", context)


@admin.register(AgentSession)
class AgentSessionAdmin(_ReadOnlyAdmin):
    """Shows the sessions that the gates name."""

    list_display = ("__str__", "agent", "reference", "created_at")
    list_filter = ("agent",)
    search_fields = ("reference",)


@admin.register(AgentStateEntry)
class AgentStateEntryAdmin(_ReadOnlyAdmin):
    """Shows who stopped or restarted an agent, with filters."""

    actions = None
    list_display = ("__str__", "created_at", "agent_name", "is_active", "actor")
    list_filter = ("is_active", "created_at")
    list_select_related = ("actor",)
