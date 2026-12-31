"""The groups and the short texts of the reasons on the page "Notifications".

Of the codes of ``reststroke.signals.refusal_codes()``, three stand alone and the
others stand in four groups, because a list of thirty boxes is not read. The
short texts are for this page only: the labels of ``reststroke.pages.reasons``
stand alone in the filters of the audit and do not change. A test fails when a
code of ``refusal_codes()`` is in no group and not alone, or in two places.
"""

from dataclasses import dataclass

from django.utils.functional import Promise
from django.utils.translation import pgettext_lazy

from reststroke.calls.arrivals import (
    ARGUMENTS_TOO_DEEP,
    DAILY_LIMIT_REACHED,
    INACTIVE_REQUESTER,
    REQUESTER_NOT_ALLOWED,
)
from reststroke.calls.decisions import REFUSED_BY_PERSON
from reststroke.rights import (
    DECLARATION_CHANGED,
    NO_RIGHT_TO_DECIDE,
    OWN_CALL_ABOVE_RIGHTS,
    OWN_CALL_RESERVED,
    REQUESTER_RIGHT_LOST,
    TARGET_CHANGED,
    TARGET_NOT_DECLARED,
    TARGET_NOT_FOUND,
    TARGET_NOT_VISIBLE,
    TOOL_REMOVED,
)
from reststroke.rules.evaluation import (
    REFUSED_BY_RULE,
    SEVERAL_APPROVALS,
    TOOL_TO_REVIEW,
)
from reststroke.statuses import AGENT_KEY_CHANGED, REQUESTER_LEFT_LIST
from reststroke.utils.codes import AGENT_DISABLED, AGENT_KEY_ENDED, DEADLINE_PASSED
from reststroke.utils.declaration import (
    CHARACTER_NOT_ALLOWED,
    MISSING_ARGUMENT,
    TEXT_TOO_LONG,
    UNEXPECTED_ARGUMENT,
    UNKNOWN_TYPE,
    UNSTORABLE_CHARACTER,
    WRONG_TYPE,
)


@dataclass(frozen=True)
class ReasonGroup:
    """The reasons of one box that chooses them all.

    Attributes:
        field: The name of the box of the group in the form.
        title: What the box says.
        hint: The line that fits each reason of the group.
        codes: The reason codes of the group, in the order of the page.
    """

    field: str
    title: Promise
    hint: Promise
    codes: tuple[str, ...]


ALONE: tuple[str, ...] = (DEADLINE_PASSED, REFUSED_BY_PERSON, REFUSED_BY_RULE)

GROUPS: tuple[ReasonGroup, ...] = (
    ReasonGroup(
        field="group_agent",
        title=pgettext_lazy("notification", "The agent could not send it"),
        hint=pgettext_lazy(
            "notification",
            "Agent stopped, key changed or ended, requester not on its list, "
            "inactive, over the daily limit or without the right to use the tool",
        ),
        codes=(
            AGENT_DISABLED,
            AGENT_KEY_CHANGED,
            AGENT_KEY_ENDED,
            REQUESTER_NOT_ALLOWED,
            REQUESTER_LEFT_LIST,
            INACTIVE_REQUESTER,
            DAILY_LIMIT_REACHED,
            REQUESTER_RIGHT_LOST,
        ),
    ),
    ReasonGroup(
        field="group_malformed",
        title=pgettext_lazy("notification", "The call was malformed"),
        hint=pgettext_lazy(
            "notification",
            "Argument missing, unknown, of the wrong type, too long, unreadable "
            "or nested too deep",
        ),
        codes=(
            MISSING_ARGUMENT,
            UNEXPECTED_ARGUMENT,
            WRONG_TYPE,
            TEXT_TOO_LONG,
            CHARACTER_NOT_ALLOWED,
            UNSTORABLE_CHARACTER,
            ARGUMENTS_TOO_DEEP,
        ),
    ),
    ReasonGroup(
        field="group_tool_or_record",
        title=pgettext_lazy(
            "notification", "Problem with the tool or the target record"
        ),
        hint=pgettext_lazy(
            "notification",
            "Tool removed, changed or declared wrongly, target record missing, "
            "hidden, not declared or changed",
        ),
        codes=(
            TOOL_REMOVED,
            DECLARATION_CHANGED,
            UNKNOWN_TYPE,
            TARGET_NOT_FOUND,
            TARGET_NOT_VISIBLE,
            TARGET_CHANGED,
            TARGET_NOT_DECLARED,
        ),
    ),
    ReasonGroup(
        field="group_approval",
        title=pgettext_lazy(
            "notification", "The approval no longer held when the call left"
        ),
        hint=pgettext_lazy(
            "notification", "Right lost, tool to review or approval missing"
        ),
        codes=(
            NO_RIGHT_TO_DECIDE,
            OWN_CALL_RESERVED,
            OWN_CALL_ABOVE_RIGHTS,
            TOOL_TO_REVIEW,
            SEVERAL_APPROVALS,
        ),
    ),
)

SHORT_TEXTS: dict[str, Promise] = {
    DEADLINE_PASSED: pgettext_lazy("notification", "Its deadline passed"),
    REFUSED_BY_PERSON: pgettext_lazy("notification", "A person refused it"),
    REFUSED_BY_RULE: pgettext_lazy("notification", "A rule refused it"),
    AGENT_DISABLED: pgettext_lazy("notification", "The agent is disabled"),
    AGENT_KEY_CHANGED: pgettext_lazy("notification", "The agent got a new key"),
    AGENT_KEY_ENDED: pgettext_lazy(
        "notification", "The key of the agent is past its end date"
    ),
    REQUESTER_NOT_ALLOWED: pgettext_lazy(
        "notification", "The agent may not act for the requester"
    ),
    REQUESTER_LEFT_LIST: pgettext_lazy(
        "notification", "The requester left the list of the agent"
    ),
    INACTIVE_REQUESTER: pgettext_lazy(
        "notification", "The requester is an inactive user"
    ),
    DAILY_LIMIT_REACHED: pgettext_lazy(
        "notification",
        "The requester reached the daily limit of calls above their rights",
    ),
    REQUESTER_RIGHT_LOST: pgettext_lazy(
        "notification", "The requester lost the right to use the tool"
    ),
    MISSING_ARGUMENT: pgettext_lazy("notification", "A required argument is missing"),
    UNEXPECTED_ARGUMENT: pgettext_lazy(
        "notification", "An argument is not declared by the tool"
    ),
    WRONG_TYPE: pgettext_lazy(
        "notification", "An argument is not of the declared type"
    ),
    TEXT_TOO_LONG: pgettext_lazy("notification", "A text is longer than allowed"),
    CHARACTER_NOT_ALLOWED: pgettext_lazy(
        "notification", "A text holds a hidden character that the tool does not allow"
    ),
    UNSTORABLE_CHARACTER: pgettext_lazy(
        "notification", "The call holds a character that cannot be stored"
    ),
    ARGUMENTS_TOO_DEEP: pgettext_lazy(
        "notification", "The arguments are nested too deep"
    ),
    UNKNOWN_TYPE: pgettext_lazy(
        "notification", "The declaration of the arguments of the tool is wrong"
    ),
    TOOL_REMOVED: pgettext_lazy("notification", "The tool was removed"),
    DECLARATION_CHANGED: pgettext_lazy(
        "notification", "The arguments no longer match the declaration of the tool"
    ),
    TARGET_NOT_FOUND: pgettext_lazy("notification", "The target record does not exist"),
    TARGET_NOT_VISIBLE: pgettext_lazy(
        "notification", "The requester cannot see the target record"
    ),
    TARGET_CHANGED: pgettext_lazy(
        "notification", "The target record changed since the call arrived"
    ),
    TARGET_NOT_DECLARED: pgettext_lazy(
        "notification", "Your site did not say who can see the target record"
    ),
    NO_RIGHT_TO_DECIDE: pgettext_lazy(
        "notification", "The person has no right to decide this call"
    ),
    OWN_CALL_RESERVED: pgettext_lazy(
        "notification", "The decision on one's own call is reserved"
    ),
    OWN_CALL_ABOVE_RIGHTS: pgettext_lazy(
        "notification", "The call is above the rights of its requester"
    ),
    TOOL_TO_REVIEW: pgettext_lazy(
        "notification", "Nobody read the current definition of the tool"
    ),
    SEVERAL_APPROVALS: pgettext_lazy(
        "notification", "The call needs several approvals"
    ),
}
