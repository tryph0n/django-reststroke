"""Tools whose current definition a person reviewed, so an "accept" rule applies."""

import json

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.urls import reverse

from reststroke.models import RuleRight, Tool


def reviewed_tool(**fields):
    """Create a tool with ``fields`` and mark its current definition reviewed."""
    tool = Tool(**fields)
    tool.reviewed_fingerprint = tool.definition_fingerprint()
    tool.save()
    return tool


def change_in_admin(client, tool, declaration, mark):
    """Post a new declaration and mark for ``tool`` to its admin change page."""
    data = {"arguments": json.dumps(declaration)}
    if mark:
        data["sends_data_out"] = "on"
    url = reverse("admin:reststroke_tool_change", args=[tool.pk])
    return client.post(url, data)


def staff(name, codenames=("change_tool", "view_tool"), right_on=None):
    """Create a staff user with the tool ``codenames``, and the right on ``right_on``."""
    user = get_user_model().objects.create_user(name, is_staff=True)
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
