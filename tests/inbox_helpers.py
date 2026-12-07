from arrival_requests import arrived_call
from django.urls import reverse


def arrive(known, answer="pending", **changes):
    return arrived_call(answer, **changes)


def url(name, call):
    return reverse(f"reststroke_inbox:{name}", args=[call.pk])
