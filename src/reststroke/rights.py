"""The rights of the people to decide the calls to a tool."""

from django.contrib.auth.models import AbstractUser

from reststroke.models import DecisionRight, Tool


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
