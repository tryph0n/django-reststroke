"""The rights of the people to decide the calls to a tool and to write its rules."""

from django.contrib.auth.models import AbstractUser
from django.db.models import QuerySet

from reststroke.models import CallRight, DecisionRight, OwnCallRight, RuleRight, Tool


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


def can_decide_own_call(user: AbstractUser, tool: Tool | None) -> bool:
    """Return whether the user may decide their own call to the tool.

    A superuser may. A tool with no ``OwnCallRight`` row reserves nothing: the
    answer is True. Else the user needs a group with such a row. This does not check the right
    to decide the calls to the tool: ``decide()`` checks it first.
    """
    if tool is None:
        return False
    if user.is_superuser:
        return True
    rows = OwnCallRight.objects.filter(tool=tool)
    if not rows.exists():
        return True
    return rows.filter(group__in=user.groups.all()).exists()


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
