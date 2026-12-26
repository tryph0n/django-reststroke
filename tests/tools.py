"""Helpers for the tests of tools: reviewed tools, admin users and calls."""

import json

from admin_pages import post_page
from agents import agent_key, make_agent
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import Client
from django.urls import reverse

from reststroke.calls.arrivals import receive_call
from reststroke.models import AgentToolRight, CallRight, DecisionRight, RuleRight, Tool


def reviewed_tool(**fields):
    """Create a tool with ``fields`` and mark its current definition reviewed."""
    tool = Tool(**fields)
    tool.reviewed_fingerprint = tool.definition_fingerprint()
    tool.save()
    return tool


def search_tool():
    """Create the reviewed tool ``search`` of the server ``docs``, with open arguments."""
    return reviewed_tool(
        server="docs", name="search", sends_data_out=False, arguments=OPEN
    )


def tool_form_data(**fields):
    """Return the POST data of the admin change page of a tool, with ``fields``."""
    return {"arguments": "{}", "approvals_needed": 1, **fields}


def change_in_admin(client, tool, declaration, mark):
    """Post a new declaration and mark for ``tool`` to its admin change page."""
    data = tool_form_data(arguments=json.dumps(declaration))
    if mark:
        data["sends_data_out"] = "on"
    url = reverse("admin:reststroke_tool_change", args=[tool.pk])
    return post_page(client, url, data)


RULE_PERMISSIONS = ("add_rule", "change_rule", "delete_rule", "view_rule")


def staff(name, codenames=("change_tool", "view_tool"), right_on=None):
    """Create a staff user with the reststroke permissions ``codenames``.

    With ``right_on``, the user also gets the right to write rules on that tool.
    """
    user = person(name, is_staff=True)
    user.user_permissions.set(
        Permission.objects.filter(
            codename__in=codenames, content_type__app_label="reststroke"
        )
    )
    if right_on is not None:
        group = Group.objects.create(name=f"{name}-group")
        RuleRight.objects.create(tool=right_on, group=group)
        user.groups.add(group)
    return user


def ready(*tools):
    """Let the agent and the requester make calls to each tool."""
    agent = make_agent()
    group = Group.objects.create(name="callers")
    person("requester", groups=[group])
    for tool in tools:
        AgentToolRight.objects.create(agent=agent, tool=tool)
        CallRight.objects.create(tool=tool, group=group)


def arrive(server="docs"):
    """Receive a call of the agent to the tool ``search`` of ``server``."""
    return receive_call(
        agent_key=agent_key("assistant"),
        requester="requester",
        server=server,
        tool="search",
        session_reference="session-1",
        origin_reference=f"origin-{server}",
        arguments={"q": "x"},
    )


def client_of(user, **options):
    """Return a test client, with the options ``options``, logged in as ``user``."""
    client = Client(**options)
    client.force_login(user)
    return client


def sign_in_filter(value, prefix=""):
    """Return the lookup that finds a person by the sign-in value ``value``."""
    return {prefix + get_user_model().USERNAME_FIELD: value}


def named(value):
    """Return the person with the sign-in value ``value``."""
    return get_user_model()._default_manager.get_by_natural_key(value)


def user_change_url(user):
    """Return the URL of the admin page of ``user``."""
    meta = user._meta
    return reverse(f"admin:{meta.app_label}_{meta.model_name}_change", args=[user.pk])


def allow_decisions(user, tool, level=0):
    """Give ``user`` the right to decide the calls to ``tool``; return the new group.

    ``level`` is the highest sensitivity level of the calls that the right covers.

    Call it once for each user: the name of the group comes from the user name.
    """
    group = Group.objects.create(name=f"{user.get_username()}-group")
    DecisionRight.objects.create(tool=tool, group=group, level=level)
    user.groups.add(group)
    return group


def person(name, tool=None, groups=(), **fields):
    """Create a user: the one place where the tests make a user with the manager.

    With ``tool``, the user gets the right to decide the calls to it; with
    ``groups``, the user joins them. ``fields`` go to the manager.
    """
    user = get_user_model().objects.create_user(name, **fields)
    if groups:
        user.groups.add(*groups)
    if tool is not None:
        allow_decisions(user, tool)
    return user


def superuser(name, **fields):
    """Create a staff user with every permission, as the manager does."""
    return person(name, is_staff=True, is_superuser=True, **fields)
