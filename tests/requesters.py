"""A requester with the right to make calls, for the tests of the rules."""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from reststroke.models import CallRight


def make_requester(tool, name="requester"):
    """Create a user with the right to make calls to the tool, and return it."""
    group, _ = Group.objects.get_or_create(name="callers")
    CallRight.objects.get_or_create(tool=tool, group=group)
    user = get_user_model().objects.create_user(name)
    user.groups.add(group)
    return user
