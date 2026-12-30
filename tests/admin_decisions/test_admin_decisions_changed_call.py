import pytest
from admin_decisions_helpers import (
    accept_url,
    change_url,
    last_entry,
    page_fingerprint,
    page_levels,
    page_messages,
    refuse_url,
    refused_message,
)
from django.contrib import messages
from tools import client_of

from reststroke.calls.decisions import FINGERPRINT_MISMATCH
from reststroke.models import Call, Decision
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db


CHANGED_MESSAGE = (
    "Cet appel a changé depuis son arrivée\u00a0: il ne peut pas être accepté, "
    "seulement refusé. Relisez-le avant de le refuser."
)
CHANGED_CLICK_MESSAGE = "Rien n’est envoyé\u00a0: le contenu a changé. Relisez l’appel."


def test_a_call_changed_before_the_decision_can_only_be_refused(call, decider):
    Call.objects.filter(pk=call.pk).update(justification="changed")
    call.refresh_from_db()
    client = client_of(decider)
    response = client.get(accept_url(call))
    assert response.status_code == 302
    assert response.url == refuse_url(call)
    assert page_messages(response) == [CHANGED_MESSAGE]
    assert page_levels(response) == [messages.ERROR]
    page = client.get(response.url)
    assert page.status_code == 200
    fingerprint = page_fingerprint(page)
    assert fingerprint == call.compute_fingerprint()
    assert fingerprint != call.fingerprint
    change_page = client.get(change_url(call)).content.decode()
    assert refuse_url(call) in change_page
    assert accept_url(call) not in change_page
    response = client.post(accept_url(call), {"fingerprint": fingerprint})
    assert response.status_code == 302
    assert response.url == refuse_url(call)
    assert page_messages(response) == [CHANGED_CLICK_MESSAGE]
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    assert last_entry(call).reason_code == FINGERPRINT_MISMATCH
    client.get(response.url)
    response = client.post(
        refuse_url(call), {"fingerprint": fingerprint, "reason": "not_requested"}
    )
    assert page_messages(response) == [refused_message(call)]
    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED


NO_FINGERPRINT_MESSAGE = (
    "La décision est arrivée sans l’empreinte de l’appel. Ouvrez l’appel de "
    "nouveau, puis acceptez-le ou refusez-le."
)


def test_a_decision_without_fingerprint_on_an_unchanged_call_is_refused(call, decider):
    response = client_of(decider).post(accept_url(call), {"fingerprint": ""})
    assert response.status_code == 302
    assert response.url == change_url(call)
    assert page_messages(response) == [NO_FINGERPRINT_MESSAGE]
    assert page_levels(response) == [messages.ERROR]
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    assert last_entry(call).reason_code == FINGERPRINT_MISMATCH


def test_an_accept_without_fingerprint_on_a_changed_call_keeps_the_changed_message(
    call, decider
):
    Call.objects.filter(pk=call.pk).update(justification="changed")
    response = client_of(decider).post(accept_url(call), {})
    assert response.status_code == 302
    assert response.url == refuse_url(call)
    assert page_messages(response) == [CHANGED_CLICK_MESSAGE]
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
