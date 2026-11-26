"""The rights of the people to decide the calls to a tool and to write its rules."""

from collections.abc import Mapping

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db.models import QuerySet
from django.utils.module_loading import import_string

from reststroke.models import (
    Agent,
    AgentToolRight,
    Call,
    CallRight,
    DecisionRight,
    OwnCallRight,
    RuleRight,
    Tool,
)
from reststroke.utils.declaration import target_values

# The user has no right to decide the calls to the tool of the call.
NO_RIGHT_TO_DECIDE = "no_right_to_decide"
# The tool reserves the decision of one's own call to a right that the user lacks.
OWN_CALL_RESERVED = "own_call_reserved"


def can_decide(user: AbstractUser, tool: Tool | None) -> bool:
    """Return whether the user can decide the calls to the tool.

    An inactive user cannot, nor can anyone when the tool is None (the tool was
    removed). An active superuser can decide on any tool. Else a member of a
    group with a ``DecisionRight`` on the tool can. The user model needs
    ``is_active``, ``is_superuser`` and ``groups`` (Django's ``PermissionsMixin``).

    The database is read at each call: no cache, so a lost right counts at once.
    """
    if not user.is_active:
        return False
    if tool is None:
        return False
    if user.is_superuser:
        return True
    return DecisionRight.objects.filter(tool=tool, group__in=user.groups.all()).exists()


def can_make_call(user: AbstractUser, tool: Tool) -> bool:
    """Return whether the user has the right to make calls to the tool.

    Same order as ``can_decide()``. A member of a group with a ``CallRight`` on
    the tool can, and so can anyone who can decide the calls to the tool: the
    right to decide includes the right to make the call.
    """
    if not user.is_active:
        return False
    if can_decide(user, tool):
        return True
    return CallRight.objects.filter(tool=tool, group__in=user.groups.all()).exists()


def agent_has_right(agent: Agent, tool: Tool) -> bool:
    """Return whether the agent has the right to call the tool."""
    return AgentToolRight.objects.filter(agent=agent, tool=tool).exists()


def can_see_target(
    user: AbstractUser, tool: Tool, arguments: Mapping[str, object]
) -> bool:
    """Return whether the user can see each record that the call names.

    The host gives, for each tool, the function that tells who sees a record:
    ``RESTSTROKE_TARGET_VISIBILITY`` maps ``"<server>/<name>"`` to the dotted
    path of ``function(user, target) -> bool``, and ``target`` is the value of
    an argument that the declaration marks ``target``. The function must give
    the same answer for a record that does not exist and for one that the user
    cannot see, and take the same path for both. A call that names a record to
    a tool with no function gives False: a missing setting never shows that a
    record exists. A call that names no record gives True. The call must
    already match the declaration of the tool (``check_arguments()``). The
    database is read at each call: no cache.
    """
    targets = target_values(tool.arguments, arguments)
    if not targets:
        return True
    path = getattr(settings, "RESTSTROKE_TARGET_VISIBILITY", {}).get(str(tool))
    if path is None:
        return False
    can_see = import_string(path)
    return all(can_see(user, target) for target in targets)


def can_decide_own_call(user: AbstractUser, tool: Tool) -> bool:
    """Return whether the user may decide their own call to the tool.

    A superuser may. A tool with no ``OwnCallRight`` row reserves nothing: the
    answer is True. Else the user needs a group with such a row. This does not
    check the right to decide the calls to the tool: the callers check it first.
    """
    if user.is_superuser:
        return True
    rows = OwnCallRight.objects.filter(tool=tool)
    if not rows.exists():
        return True
    return rows.filter(group__in=user.groups.all()).exists()


def decision_refusal(user: AbstractUser, call: Call) -> str | None:
    """Return the reason code that bars the user from deciding the call, or None.

    ``NO_RIGHT_TO_DECIDE`` when the user cannot decide the calls to the tool of
    the call; else ``OWN_CALL_RESERVED`` when the user is the requester and the
    tool reserves the decision of one's own call to a right that they lack. The
    status and the fingerprint of the call are not checked here. ``decide()``
    and the admin both use this, so the links shown are the decisions allowed.
    """
    if not can_decide(user, call.tool):
        return NO_RIGHT_TO_DECIDE
    if call.requester_id == user.pk and not can_decide_own_call(user, call.tool):
        return OWN_CALL_RESERVED
    return None


def can_write_rules(user: AbstractUser, tool: Tool | None) -> bool:
    """Return whether the user can write the rules on the tool.

    Same order as ``can_decide()``, with ``RuleRight``. The database is read at
    each call: no cache, so a lost right counts at once.
    """
    if not user.is_active:
        return False
    if tool is None:
        return False
    if user.is_superuser:
        return True
    return RuleRight.objects.filter(tool=tool, group__in=user.groups.all()).exists()


def rule_tools(user: AbstractUser) -> QuerySet[Tool]:
    """Return the tools on which the user can write rules."""
    if not user.is_active:
        return Tool.objects.none()
    if user.is_superuser:
        return Tool.objects.all()
    return Tool.objects.filter(rule_rights__group__in=user.groups.all()).distinct()
