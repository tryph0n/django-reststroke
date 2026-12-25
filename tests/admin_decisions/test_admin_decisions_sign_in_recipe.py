"""A decision of another sign-in way in the admin that the recipe of step 6 binds.

The cases of ``test_admin_decisions_sign_in.py`` run with the recipe too. These
ones need it: the pages that the recipe lets through and the ones that it stops.
"""

import pytest
from admin_decisions_helpers import accept_url, last_entry, refuse_url
from django.db import connection
from django.test import Client
from django.urls import reverse
from sign_in_checks import (
    IDP,
    LOCAL,
    LOCKED_ROWS,
    MISSING,
    note_locks,
    signed_in_client,
    the_page,
)
from tools import person

from reststroke.calls.decisions import FINGERPRINT_MISMATCH
from reststroke.models import AuditEntry, Decision
from reststroke.sign_in_ways import SIGN_IN_WAY_NOT_ALLOWED
from reststroke.statuses import CallStatus

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("recipe")]


def refused_page(client):
    return the_page(client.get(reverse("admin:reststroke_call_accept", args=[MISSING])))


def test_the_pages_of_a_decision_give_the_403_to_a_get_and_write_no_entry(
    settings, call, decider
):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    client = signed_in_client(settings, decider, LOCAL)
    entries = AuditEntry.objects.count()

    responses = [client.get(accept_url(call)), client.get(refuse_url(call))]

    assert [response.status_code for response in responses] == [403, 403]
    assert [the_page(response) for response in responses] == [refused_page(client)] * 2
    assert AuditEntry.objects.count() == entries


def test_the_state_page_of_a_call_gives_the_admin_login_and_writes_no_entry(
    settings, call, decider
):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    client = signed_in_client(settings, decider, LOCAL)
    entries = AuditEntry.objects.count()

    response = client.get(reverse("admin:reststroke_call_state", args=[call.pk]))

    assert response.status_code == 302
    assert response["Location"].startswith(reverse("admin:login"))
    assert AuditEntry.objects.count() == entries


@pytest.mark.parametrize(
    "fields",
    [{"is_staff": False}, {"is_staff": True, "is_active": False}],
    ids=["not staff", "inactive"],
)
def test_a_person_whom_the_admin_site_refuses_gets_the_admin_login_on_a_decision(
    settings, call, fields
):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    user = person("plain", **fields)
    entries = AuditEntry.objects.count()

    response = signed_in_client(settings, user, LOCAL).post(
        accept_url(call), {"fingerprint": call.compute_fingerprint()}
    )

    assert response.status_code == 302
    assert response["Location"].startswith(reverse("admin:login"))
    assert AuditEntry.objects.count() == entries
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING


@pytest.mark.parametrize("csrf_middleware", [True, False], ids=["with", "without"])
def test_a_decision_with_no_csrf_token_gets_the_csrf_403_and_writes_no_entry(
    settings, call, decider, csrf_middleware
):
    if not csrf_middleware:
        settings.MIDDLEWARE = [
            name for name in settings.MIDDLEWARE if "CsrfViewMiddleware" not in name
        ]
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    client = Client(enforce_csrf_checks=True)
    client.force_login(decider, backend=LOCAL)
    entries = AuditEntry.objects.count()

    response = client.post(
        accept_url(call), {"fingerprint": call.compute_fingerprint()}
    )

    assert response.status_code == 403
    assert "CSRF" in response.content.decode()
    assert AuditEntry.objects.count() == entries
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()


def test_a_way_that_the_host_refuses_under_the_lock_gets_the_403_and_the_entry(
    settings, call, decider
):
    settings.RESTSTROKE_PERSON_SIGN_IN_CHECK = (
        "sign_in_checks.true_until_a_row_is_locked"
    )
    client = signed_in_client(settings, decider, LOCAL)
    entries = AuditEntry.objects.filter(call=call).count()
    LOCKED_ROWS.clear()

    with connection.execute_wrapper(note_locks):
        response = client.post(
            accept_url(call), {"fingerprint": call.compute_fingerprint()}
        )

    assert LOCKED_ROWS
    assert response.status_code == 403
    assert "reststroke/sign_in_refused.html" in [t.name for t in response.templates]
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    assert AuditEntry.objects.filter(call=call).count() == entries + 1
    entry = last_entry(call)
    assert (entry.reason_code, entry.person) == (SIGN_IN_WAY_NOT_ALLOWED, decider)


def test_a_way_that_the_host_refuses_after_the_lock_gets_the_403(
    settings, call, decider
):
    settings.RESTSTROKE_PERSON_SIGN_IN_CHECK = (
        "sign_in_checks.true_at_the_first_call_only"
    )
    client = signed_in_client(settings, decider, LOCAL)
    entries = AuditEntry.objects.filter(call=call).count()

    response = client.post(accept_url(call), {"fingerprint": "stale"})

    assert response.status_code == 403
    assert "reststroke/sign_in_refused.html" in [t.name for t in response.templates]
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    assert AuditEntry.objects.filter(call=call).count() == entries + 1
    assert last_entry(call).reason_code == FINGERPRINT_MISMATCH
