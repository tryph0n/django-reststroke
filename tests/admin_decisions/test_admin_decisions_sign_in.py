import pytest
from admin_decisions_helpers import (
    accept_url,
    change_url,
    last_entry,
    page_fingerprint,
    page_messages,
)
from django.db import connections
from django.urls import reverse
from sign_in_checks import IDP, LOCAL, MISSING, signed_in_client, the_page
from tools import staff

from reststroke.models import AuditEntry, Decision, Rule
from reststroke.pages.decision_view import SHOW_NEW_CONTENT
from reststroke.rights import NO_RIGHT_TO_DECIDE
from reststroke.sign_in_ways import SIGN_IN_WAY_NOT_ALLOWED
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True, params=["without the recipe", "with the recipe"])
def _admin_binding(request):
    """Run each case of this file with the admin as it is, then with the recipe of step 6."""
    if request.param == "with the recipe":
        request.getfixturevalue("recipe")


def accept(client, call):
    fingerprint = page_fingerprint(client.get(accept_url(call)))
    return client.post(accept_url(call), {"fingerprint": fingerprint})


def test_the_admin_accepts_for_a_way_that_the_host_names(settings, call, decider):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]

    response = accept(signed_in_client(settings, decider, IDP), call)

    assert response.url == change_url(call)
    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED
    assert Decision.objects.get().decided_by == decider


def missing_call_page(client):
    return the_page(client.get(reverse("admin:reststroke_call_accept", args=[MISSING])))


@pytest.mark.parametrize(
    ("holder", "name", "data", "atomic"),
    [
        ("decider", "accept", {"personal_rule": "on"}, False),
        ("decider", "refuse", {"reason": "No, the query is wrong"}, False),
        ("viewer", "accept", {}, False),
        ("decider", "accept", {"personal_rule": "on"}, True),
    ],
    ids=[
        "decider accepts",
        "decider refuses",
        "viewer with no right accepts",
        "decider accepts with atomic requests",
    ],
)
def test_a_decision_from_a_barred_session_gets_the_403_and_is_audited(
    settings, monkeypatch, call, decider, holder, name, data, atomic
):
    if atomic:
        monkeypatch.setitem(connections.settings["default"], "ATOMIC_REQUESTS", True)
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    user = decider if holder == "decider" else staff("viewer", ("view_call",))
    client = signed_in_client(settings, user, LOCAL)
    entries_before = AuditEntry.objects.filter(call=call).count()

    response = client.post(
        reverse(f"admin:reststroke_call_{name}", args=[call.pk]),
        {"fingerprint": call.compute_fingerprint(), **data},
    )

    assert response.status_code == 403
    assert the_page(response) == missing_call_page(client)
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    assert not Rule.objects.exists()
    assert not page_messages(response)
    assert AuditEntry.objects.filter(call=call).count() == entries_before + 1
    entry = last_entry(call)
    expected = SIGN_IN_WAY_NOT_ALLOWED if holder == "decider" else NO_RIGHT_TO_DECIDE
    assert (entry.reason_code, entry.person) == (expected, user)


def test_a_person_who_may_not_view_the_call_gets_the_same_403_and_no_entry(
    settings, call
):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    client = signed_in_client(settings, staff("blind", ("view_tool",)), LOCAL)
    entries_before = AuditEntry.objects.count()

    for name in ("accept", "refuse"):
        response = client.post(
            reverse(f"admin:reststroke_call_{name}", args=[call.pk]),
            {"fingerprint": call.compute_fingerprint(), "reason": "No, wrong"},
        )

        assert response.status_code == 403
        assert the_page(response) == missing_call_page(client)
    assert AuditEntry.objects.count() == entries_before


@pytest.mark.parametrize(
    "data",
    [{}, {SHOW_NEW_CONTENT: "1"}],
    ids=["no reason", "new content"],
)
def test_a_refusal_with_no_valid_reason_and_the_new_content_button_show_no_call(
    settings, call, decider, data
):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    client = signed_in_client(settings, decider, LOCAL)
    entries_before = AuditEntry.objects.count()

    response = client.post(
        reverse("admin:reststroke_call_refuse", args=[call.pk]),
        {"fingerprint": call.compute_fingerprint(), **data},
    )

    assert response.status_code == 403
    assert the_page(response) == missing_call_page(client)
    assert AuditEntry.objects.count() == entries_before
    assert not Decision.objects.exists()
