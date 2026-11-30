"""Tools whose current definition a person reviewed, so an "accept" rule applies."""

from reststroke.models import Tool


def reviewed_tool(**fields):
    """Create a tool with ``fields`` and mark its current definition reviewed."""
    tool = Tool(**fields)
    tool.reviewed_fingerprint = tool.definition_fingerprint()
    tool.save()
    return tool
