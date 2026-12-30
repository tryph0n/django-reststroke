import re

from arrival_requests import arrived_call
from django.contrib.messages import get_messages
from django.urls import reverse

from reststroke.models import AuditEntry


def arrive(answer="pending", **changes):
    return arrived_call(answer, **changes)


def refused_message(call):
    return f"Appel {call.pk} refusé."


def page_messages(response):
    return [str(message) for message in get_messages(response.wsgi_request)]


def page_levels(response):
    return [message.level for message in get_messages(response.wsgi_request)]


def page_fingerprint(response):
    found = re.search(
        r'<input type="hidden" name="fingerprint" value="([0-9a-f]*)">',
        response.content.decode(),
    )
    assert found
    return found.group(1)


def accept_url(call):
    return reverse("admin:reststroke_call_accept", args=[call.pk])


def refuse_url(call):
    return reverse("admin:reststroke_call_refuse", args=[call.pk])


def change_url(call):
    return reverse("admin:reststroke_call_change", args=[call.pk])


def last_entry(call):
    return AuditEntry.objects.filter(call=call).last()


def set_entries(call, *entries):
    # The protected manager refuses the delete: clear the arrival entry through the base manager.
    AuditEntry._base_manager.filter(call=call).delete()
    for old_status, new_status, rule, code in entries:
        AuditEntry.objects.create(
            call=call,
            old_status=old_status,
            new_status=new_status,
            rule=rule,
            reason_code=code,
        )
