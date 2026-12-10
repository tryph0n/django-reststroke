"""The rights of the people to decide the calls to a tool and to write its rules."""

from collections.abc import Callable, Mapping

from django.conf import settings
from django.contrib.auth import get_user_model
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

# A call names a record that exists and that the requester cannot see.
TARGET_NOT_VISIBLE = "target_not_visible"
# A call names a record that does not exist, as the host function says.
TARGET_NOT_FOUND = "target_not_found"
# A call names a record to a tool for which the host gave no function.
TARGET_NOT_DECLARED = "target_not_declared"
# The user has no right to decide the calls to the tool of the call.
NO_RIGHT_TO_DECIDE = "no_right_to_decide"
# The tool reserves the decision of one's own call to a right that the user lacks.
OWN_CALL_RESERVED = "own_call_reserved"
# The call arrived above the rights of its requester: another person decides it.
OWN_CALL_ABOVE_RIGHTS = "own_call_above_rights"
# The tool of an accepted call was removed before the gate forwards it.
TOOL_REMOVED = "tool_removed"
# The declaration of the tool changed after the acceptance and the arguments of
# the call no longer match it, so its targets cannot be checked.
DECLARATION_CHANGED = "declaration_changed"
# The requester of a call within their rights lost the right to make calls to
# the tool after the acceptance.
REQUESTER_RIGHT_LOST = "requester_right_lost"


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


def can_decide_any(user: AbstractUser) -> bool:
    """Return whether the user can decide the calls to at least one tool.

    Same rule as ``can_decide()``, for any tool: an active superuser can, and so
    can an active member of a group with a ``DecisionRight``. The database is
    read at each call: no cache, so a lost right counts at once.
    """
    if not user.is_active:
        return False
    if user.is_superuser:
        return True
    return DecisionRight.objects.filter(group__in=user.groups.all()).exists()


def may_view_calls(user: AbstractUser) -> bool:
    """Return whether the user may view the calls in the call admin.

    An active staff user with the permission ``reststroke.view_call`` or
    ``reststroke.change_call`` may, the rule of Django's
    ``ModelAdmin.has_view_permission``. The permission alone opens no page,
    because the admin lets in only staff users.
    """
    return (
        user.is_active
        and user.is_staff
        and (
            user.has_perm("reststroke.view_call")
            or user.has_perm("reststroke.change_call")
        )
    )


def call_visibility(user: AbstractUser) -> Callable[[Call], bool]:
    """Return a test that tells whether the user may see an earlier call in detail.

    An inactive user sees none. An active user sees a call when they may decide
    the calls to its tool (``can_decide()``: the call opens for them in the
    inbox), or when they are its requester (the inbox page "in my name" shows
    it to them), or when they are staff with the permission
    ``reststroke.view_call`` or ``reststroke.change_call``
    (``may_view_calls()``: the admin shows them every call).

    The tools that the user may decide are read once, with one query, and the
    staff test once, so that the returned test makes no query for a call.

    Args:
        user: The reader.

    Returns:
        A function from a call to True when the user may see it.
    """
    if not user.is_active:
        return lambda call: False
    if may_view_calls(user):
        return lambda call: True
    if user.is_superuser:
        return lambda call: call.requester_id == user.pk or call.tool_id is not None
    tool_ids = set(
        DecisionRight.objects.filter(group__in=user.groups.all()).values_list(
            "tool_id", flat=True
        )
    )
    return lambda call: call.requester_id == user.pk or call.tool_id in tool_ids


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


def target_refusal(
    user: AbstractUser, tool: Tool, arguments: Mapping[str, object]
) -> str | None:
    """Return the code of the first record that the user cannot see, or None.

    The host gives, for each tool, the function that tells who sees a record:
    ``RESTSTROKE_TARGET_VISIBILITY`` maps ``"<server>/<name>"`` to the dotted
    path of ``function(user, target)``, and ``target`` is the value of an
    argument that the declaration marks ``target``. The function returns True
    when the user can see the record, False when the record exists and the user
    cannot see it, and None when it does not exist. It must take the same path
    and the same time for the last two, because the timing must not show that a
    record exists. It must not raise: an error would give an HTTP 500 for one case and a
    refusal for the other, and so show which case it is. The codes are
    ``TARGET_NOT_VISIBLE``, ``TARGET_NOT_FOUND`` and, for a call that names a record to
    a tool with no function (a missing setting never shows that a record exists),
    ``TARGET_NOT_DECLARED``; each gives the gate ``TARGET_NOT_VISIBLE``
    (``public_reason()``). A call that names no record gives None. The call must already
    match the declaration of the tool (``check_arguments()``). The database is read at
    each call: no cache.
    """
    targets = target_values(tool.arguments, arguments)
    if not targets:
        return None
    path = getattr(settings, "RESTSTROKE_TARGET_VISIBILITY", {}).get(str(tool))
    if path is None:
        return TARGET_NOT_DECLARED
    can_see = import_string(path)
    for target in targets:
        seen = can_see(user, target)
        if seen is None:
            return TARGET_NOT_FOUND
        if seen is not True:
            return TARGET_NOT_VISIBLE
    return None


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
    the call; else, when the user is the requester, ``OWN_CALL_ABOVE_RIGHTS`` for
    a call that arrived above their rights (a right to decide that they got
    after the arrival does not change the class, #124), or ``OWN_CALL_RESERVED``
    when the tool reserves the decision of one's own call to a right that they
    lack. The status and the fingerprint of the call are not checked here.
    ``decide()`` and the admin both use this, so the links shown are the
    decisions allowed.
    """
    if not can_decide(user, call.tool):
        return NO_RIGHT_TO_DECIDE
    if call.requester_id == user.pk:
        if call.rights_class == Call.RightsClass.ABOVE:
            return OWN_CALL_ABOVE_RIGHTS
        if not can_decide_own_call(user, call.tool):
            return OWN_CALL_RESERVED
    return None


def deciders_of(call_id: str) -> list[AbstractUser]:
    """Return the persons who may decide the call, as of now.

    They are the active members of the groups with a ``DecisionRight`` on the
    tool of the call, except a requester whom ``decision_refusal()`` bars from
    their own call. A superuser counts only as a member of such a group: the
    decision view names superusers apart, so an empty list means that only a
    superuser may decide. A call whose tool was removed, or that does not
    exist, has none. The database is read at each call: no cache, and the check
    is the one of the decision.

    Args:
        call_id: The identifier of the call, as ``call_waiting`` gives it.

    Returns:
        The users, in the order of their keys.
    """
    try:
        call = Call.objects.select_related("tool").get(pk=call_id)
    except (Call.DoesNotExist, ValueError):
        return []
    if call.tool is None:
        return []
    members = (
        get_user_model()
        ._default_manager.filter(
            is_active=True,
            groups__reststroke_decision_rights__tool=call.tool,
        )
        .distinct()
        .order_by("pk")
    )
    return [user for user in members if decision_refusal(user, call) is None]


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
