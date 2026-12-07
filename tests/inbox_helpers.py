from arrival_requests import arrived_call
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.urls import reverse

from reststroke.models import DecisionRight


def person(name, tool=None):
    """Create a user, with the right to decide the calls to ``tool`` if given."""
    user = get_user_model().objects.create_user(name)
    if tool is not None:
        group = Group.objects.create(name=f"{name}-group")
        DecisionRight.objects.create(tool=tool, group=group)
        user.groups.add(group)
    return user


def arrive(known, answer="pending", **changes):
    return arrived_call(answer, **changes)


def url(name, call):
    return reverse(f"reststroke_inbox:{name}", args=[call.pk])
