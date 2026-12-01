"""The review of a tool by a person who writes the rules on it (#188)."""

import difflib
import json
from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import transaction

from reststroke.activations import NO_RIGHT_TO_WRITE_RULES
from reststroke.models import Tool, ToolReview
from reststroke.rights import can_write_rules
from reststroke.utils.characters import show_hidden

# The tool is reviewed already: nothing waits for a review.
NOT_TO_REVIEW = "not_to_review"
# No stored tool list holds the definition of the tool: no list has reported
# it yet, or the last report of its server was refused (#291).
DEFINITION_UNKNOWN = "definition_unknown"
# The definition is not the one that the user saw.
DEFINITION_CHANGED = "definition_changed"


class ReviewRefused(Exception):
    """A review that reststroke refuses, with the code of the reason."""

    def __init__(self, reason_code: str) -> None:
        self.reason_code = reason_code
        super().__init__(reason_code)


def review_tool(tool: Tool, user: AbstractUser, fingerprint: str) -> ToolReview:
    """Mark reviewed the definition that the user saw, and return the record.

    The tool is read again under a row lock, so a report of the gate or a
    change in the admin cannot commit between the check and the write. The
    right is checked first, then that the tool is to review, then that a
    definition is known, then that the current fingerprint is ``fingerprint``,
    the one that the page showed (CWE-367). The record and the reviewed
    fingerprint are in one transaction. A refusal writes nothing and raises
    ``ReviewRefused``.

    Args:
        tool: The tool to review; only its pk is used.
        user: The person who reviews.
        fingerprint: The fingerprint of the definition that the page showed.

    Returns:
        The record of the review.

    Raises:
        ReviewRefused: The user has no right to write rules on the tool, the
            tool is not to review, no definition is known, or the current
            fingerprint is not ``fingerprint``.
    """
    with transaction.atomic():
        locked = Tool.objects.select_for_update().get(pk=tool.pk)
        if not can_write_rules(user, locked):
            raise ReviewRefused(NO_RIGHT_TO_WRITE_RULES)
        if not locked.to_review:
            raise ReviewRefused(NOT_TO_REVIEW)
        if not locked.definition:
            raise ReviewRefused(DEFINITION_UNKNOWN)
        current = locked.definition_fingerprint()
        if fingerprint != current:
            raise ReviewRefused(DEFINITION_CHANGED)
        locked.reviewed_fingerprint = current
        locked.save(update_fields=["reviewed_fingerprint"])
        return ToolReview.objects.create(
            tool=locked,
            server_name=locked.server,
            tool_name=locked.name,
            actor=user,
            fingerprint=current,
            seen=locked.definition_view(),
        )


def _lines(view: dict[str, Any]) -> list[str]:
    text = json.dumps(view, ensure_ascii=False, indent=2, sort_keys=True)
    return [show_hidden(line) for line in text.split("\n")]


def definition_text(view: dict[str, Any]) -> str:
    """Return a definition of a tool as indented JSON.

    Each hidden character (invisible, format, direction-changing) is shown as
    an escape, so the person reads all of the text.

    Args:
        view: The definition, as ``Tool.definition_view()`` gives it and
            ``ToolReview.seen`` keeps it.

    Returns:
        The JSON text, indented by two spaces, with sorted keys.
    """
    return "\n".join(_lines(view))


def changes_since_review(tool: Tool) -> list[str] | None:
    """Return the lines that changed since the last review of the tool.

    The lines are a unified diff of the last reviewed definition and the
    current one, with no file header. An empty list means no change.

    Args:
        tool: The tool to compare.

    Returns:
        The diff lines, or ``None`` when no person reviewed the tool yet.
    """
    last = tool.reviews.order_by("-created_at", "-pk").first()
    if last is None:
        return None
    diff = difflib.unified_diff(
        _lines(last.seen), _lines(tool.definition_view()), n=3, lineterm=""
    )
    return [line for line in diff if not line.startswith(("---", "+++"))]
