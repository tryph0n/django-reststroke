"""The definitions of the tools that a gate reports (#187).

On each ``tools/list``, the gate reports what a tool server serves. reststroke
stores the definition of each served tool that it knows, by its server and its
name; a new definition makes the tool to review (``Tool.to_review``). A served
tool that reststroke does not know is left out: only the host adds a tool, so a
tool server cannot add one. The definition stays untrusted: its annotations,
such as ``readOnlyHint``, decide nothing in reststroke.

After a report that reststroke refuses, reststroke forgets the definitions of
all the tools of that server, so each one is to review again (#291).
"""

import logging
from collections.abc import Mapping

from django.db import transaction

from reststroke.models import Tool
from reststroke.utils.log_fields import (
    Event,
    log_fields,
)

# The name that Public API publishes, kept when the module moves.
logger = logging.getLogger("reststroke.definitions")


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


def forget_definitions(server: str, code: str) -> None:
    """Forget the definition of each tool of a server after a refused report.

    A refused report does not tell which tools changed, so each tool of the
    server, also one that the report does not name, gets an empty definition
    and an empty reviewed fingerprint: it is to review, and its review is
    refused until a stored report brings its definition. The forget is sticky:
    a later stored report does not make a tool reviewed, also when it brings
    back the reviewed definition, so a report that arrives late or comes from
    another gate cannot undo it. The rows are locked in pk order, as in
    ``store_definitions()``, so the two cannot deadlock, and a review that
    committed before is erased. A tool already forgotten is not written again.
    One ``WARNING`` line names the server and the code, so the operator knows
    why its tools wait for a review.

    Args:
        server: The name of the tool server, with no U+0000 or surrogate code
            point (``has_unstorable()``).
        code: The code of the refusal, a short code.
    """
    with transaction.atomic():
        tools = Tool.objects.select_for_update().filter(server=server).order_by("pk")
        for tool in tools:
            if tool.definition or tool.reviewed_fingerprint:
                tool.definition = {}
                tool.reviewed_fingerprint = ""
                tool.save(update_fields=["definition", "reviewed_fingerprint"])
    logger.warning(
        "tool report refused, the tools of the server wait for a review: "
        "server=%r code=%s",
        server,
        code,
        extra=log_fields(Event.TOOL_REPORT_REFUSED, server=server, code=code),
    )
