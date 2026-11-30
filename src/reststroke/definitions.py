"""The definitions of the tools that a gate reports (#187).

On each ``tools/list``, the gate reports what a tool server serves. reststroke
stores the definition of each served tool that it knows, by its server and its
name; a new definition makes the tool to review (``Tool.to_review``). A served
tool that reststroke does not know is left out: only the host adds a tool, so a
tool server cannot add one. The definition stays untrusted: its annotations,
such as ``readOnlyHint``, decide nothing in reststroke.
"""

from collections.abc import Mapping

from django.db import transaction

from reststroke.models import Tool


def store_definitions(server: str, definitions: Mapping[str, object]) -> None:
    """Store the served definition of each known tool of a server.

    The rows are locked in pk order, so two reports at the same moment cannot
    deadlock. A definition with the same canonical form as the stored one
    writes nothing, so a tool stays reviewed while its server serves the
    reviewed definition.

    Args:
        server: The name of the tool server, as the gate names it.
        definitions: The definition of each served tool, by tool name, without
            the name.
    """
    with transaction.atomic():
        tools = (
            Tool.objects.select_for_update()
            .filter(server=server, name__in=list(definitions))
            .order_by("pk")
        )
        for tool in tools:
            stored = tool.definition_fingerprint()
            tool.definition = definitions[tool.name]
            if tool.definition_fingerprint() != stored:
                tool.save(update_fields=["definition"])
