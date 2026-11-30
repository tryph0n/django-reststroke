"""Tools whose current definition a person reviewed, so an "accept" rule applies."""

import json

from django.urls import reverse

from reststroke.models import Tool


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
