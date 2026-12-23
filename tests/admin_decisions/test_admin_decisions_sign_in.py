import pytest
from admin_decisions_helpers import (
    accept_url,
    change_url,
    last_entry,
    page_fingerprint,
    page_messages,
    refuse_url,
)
from django.test import Client
from sign_in_checks import BACKENDS, CHECK, IDP, LOCAL, SHARED

from reststroke.models import Decision
from reststroke.pages.decision_messages import DECISION_MESSAGES
from reststroke.sign_in_ways import SIGN_IN_WAY_NOT_ALLOWED
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

NOT_ALLOWED_MESSAGE = str(DECISION_MESSAGES[SIGN_IN_WAY_NOT_ALLOWED])


def signed_in(settings, user, backend, **session):
    settings.AUTHENTICATION_BACKENDS = BACKENDS
    client = Client()
    client.force_login(user, backend=backend)
    stored = client.session
    for key, value in session.items():
        stored[key] = value
    stored.save()
    return client


@pytest.mark.parametrize("superuser", [False, True])
@pytest.mark.parametrize(
    ("backend", "session", "setting", "decided"),
    [
        (IDP, {}, {"RESTSTROKE_DECIDING_BACKENDS": [IDP]}, True),
        (LOCAL, {}, {"RESTSTROKE_DECIDING_BACKENDS": [IDP]}, False),
        (LOCAL, {}, {}, True),
        (SHARED, {"way": "idp"}, {"RESTSTROKE_DECIDING_CHECK": CHECK}, True),
        (SHARED, {"way": "local"}, {"RESTSTROKE_DECIDING_CHECK": CHECK}, False),
    ],
)
def test_the_admin_accepts_only_for_a_way_that_the_host_names(
    settings, call, decider, superuser, backend, session, setting, decided
):
    for name, value in setting.items():
        setattr(settings, name, value)
    decider.is_superuser = superuser
    decider.save()
    client = signed_in(settings, decider, backend, **session)
    fingerprint = page_fingerprint(client.get(accept_url(call)))

    response = client.post(accept_url(call), {"fingerprint": fingerprint})

    assert response.status_code == 302
    assert response.url == change_url(call)
    call.refresh_from_db()
    if decided:
        assert call.status == CallStatus.ACCEPTED
        assert Decision.objects.get().decided_by == decider
        return
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    assert last_entry(call).reason_code == SIGN_IN_WAY_NOT_ALLOWED
    assert page_messages(response) == [NOT_ALLOWED_MESSAGE]


def test_the_admin_refusal_by_a_way_that_is_not_named_keeps_the_call_waiting(
    settings, call, decider
):
    settings.RESTSTROKE_DECIDING_BACKENDS = [IDP]
    client = signed_in(settings, decider, LOCAL)
    fingerprint = page_fingerprint(client.get(refuse_url(call)))

    response = client.post(
        refuse_url(call), {"fingerprint": fingerprint, "reason": "Out of scope"}
    )

    assert response.status_code == 302
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    assert last_entry(call).reason_code == SIGN_IN_WAY_NOT_ALLOWED
    assert page_messages(response) == [NOT_ALLOWED_MESSAGE]
