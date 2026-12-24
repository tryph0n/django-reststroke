import pytest
from admin_decisions_helpers import (
    accept_url,
    change_url,
    last_entry,
    page_fingerprint,
    page_messages,
)
from sign_in_checks import IDP, LOCAL, signed_in_client

from reststroke.models import Decision
from reststroke.pages.decision_messages import DECISION_MESSAGES
from reststroke.sign_in_ways import SIGN_IN_WAY_NOT_ALLOWED
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

NOT_ALLOWED_MESSAGE = str(DECISION_MESSAGES[SIGN_IN_WAY_NOT_ALLOWED])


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


def test_the_admin_refuses_a_way_that_is_not_named_and_leaves_the_call_waiting(
    settings, call, decider
):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]

    response = accept(signed_in_client(settings, decider, LOCAL), call)

    assert response.status_code == 302
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    assert last_entry(call).reason_code == SIGN_IN_WAY_NOT_ALLOWED
    assert page_messages(response) == [NOT_ALLOWED_MESSAGE]
