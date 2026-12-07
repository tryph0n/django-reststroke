import pytest
from admin_decisions_helpers import (
    accept_url,
    arrive,
    change_url,
    client_of,
    last_entry,
    page_levels,
    page_messages,
    refuse_url,
)
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db import connections
from django.test import Client
from django.urls import reverse
from tools import staff

from reststroke.calls.decisions import ALREADY_DECIDED
from reststroke.models import AuditEntry, Call, DecisionRight, OwnCallRight
from reststroke.rights import (
    NO_RIGHT_TO_DECIDE,
    OWN_CALL_ABOVE_RIGHTS,
    OWN_CALL_RESERVED,
)
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db


NO_RIGHT_MESSAGE = "Vous ne pouvez pas décider les appels à l'outil de cet appel."


DECIDED_MESSAGE = "Cet appel n'attend plus de décision."


OWN_CALL_RESERVED_MESSAGE = (
    "L'outil de cet appel réserve la décision de son propre appel : "
    "une autre personne doit la prendre."
)


OWN_CALL_ABOVE_RIGHTS_MESSAGE = (
    "Cet appel est arrivé au-delà des droits de son demandeur : "
    "une autre personne doit le décider."
)


def test_a_reserved_own_call_has_no_link_and_its_post_shows_the_message(
    known, tool, decider
):
    requester = known
    requester.is_staff = True
    requester.save()
    requester.user_permissions.set(Permission.objects.filter(codename="view_call"))
    requester.groups.set(decider.groups.all())
    OwnCallRight.objects.create(tool=tool, group=Group.objects.create(name="reserved"))
    call = arrive(requester)
    client = client_of(requester)

    page = client.get(change_url(call)).content.decode()
    assert accept_url(call) not in page
    assert refuse_url(call) not in page
    assert client.get(accept_url(call)).status_code == 403

    response = client.post(
        accept_url(call), {"fingerprint": call.compute_fingerprint()}
    )

    assert response.status_code == 302
    assert page_messages(response) == [OWN_CALL_RESERVED_MESSAGE]
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert last_entry(call).reason_code == OWN_CALL_RESERVED


def test_an_own_call_above_the_rights_has_no_link_and_its_post_shows_the_message(
    known, tool, decider
):
    call = arrive(known)
    assert call.rights_class == Call.RightsClass.ABOVE
    known.is_staff = True
    known.save()
    known.user_permissions.set(Permission.objects.filter(codename="view_call"))
    known.groups.set(decider.groups.all())
    client = client_of(known)

    page = client.get(change_url(call)).content.decode()
    assert accept_url(call) not in page
    assert refuse_url(call) not in page
    assert client.get(accept_url(call)).status_code == 403

    response = client.post(
        accept_url(call), {"fingerprint": call.compute_fingerprint()}
    )

    assert response.status_code == 302
    assert page_messages(response) == [OWN_CALL_ABOVE_RIGHTS_MESSAGE]
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert last_entry(call).reason_code == OWN_CALL_ABOVE_RIGHTS


def test_a_person_without_the_right_cannot_open_the_pages(call, viewer):
    client = client_of(viewer)
    assert client.get(accept_url(call)).status_code == 403
    assert client.get(refuse_url(call)).status_code == 403


def test_a_decision_without_the_right_is_refused_and_audited(call, viewer):
    response = client_of(viewer).post(
        accept_url(call), {"fingerprint": call.compute_fingerprint()}
    )
    assert response.status_code == 302
    assert response.url == change_url(call)
    assert page_messages(response) == [NO_RIGHT_MESSAGE]
    assert page_levels(response) == [messages.ERROR]
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    entry = last_entry(call)
    assert entry.reason_code == NO_RIGHT_TO_DECIDE
    assert entry.actor == viewer


def test_a_refused_decision_stays_audited_with_atomic_requests(
    call, viewer, monkeypatch
):
    monkeypatch.setitem(connections.settings["default"], "ATOMIC_REQUESTS", True)
    response = client_of(viewer).post(
        accept_url(call), {"fingerprint": call.compute_fingerprint()}
    )
    assert response.status_code == 302
    assert last_entry(call).reason_code == NO_RIGHT_TO_DECIDE


def test_the_pages_need_the_view_permission_of_calls(call, tool):
    user = staff("blind", ())
    group = Group.objects.create(name="blind-deciders")
    DecisionRight.objects.create(tool=tool, group=group)
    user.groups.add(group)
    client = client_of(user)
    before = AuditEntry.objects.count()
    for url in (accept_url(call), refuse_url(call)):
        assert client.get(url).status_code == 403
        response = client.post(url, {"fingerprint": call.compute_fingerprint()})
        assert response.status_code == 403
    assert AuditEntry.objects.count() == before
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING


def make_user(kind, tool):
    user = get_user_model().objects.create_user(kind)
    user.user_permissions.set(Permission.objects.filter(codename="view_call"))
    group = Group.objects.create(name=f"{kind}-group")
    DecisionRight.objects.create(tool=tool, group=group)
    user.groups.add(group)
    return user


@pytest.mark.parametrize("kind", ["non-staff"])
@pytest.mark.parametrize("outcome", ["accept", "refuse"])
@pytest.mark.parametrize("method", ["post"])
def test_the_pages_refuse_a_user_without_admin_access(
    call, tool, kind, outcome, method
):
    client = Client()
    client.force_login(make_user(kind, tool))
    url = reverse(f"admin:reststroke_call_{outcome}", args=[call.pk])
    before = AuditEntry.objects.count()
    response = getattr(client, method)(url, {"fingerprint": call.compute_fingerprint()})
    assert response.status_code == 302
    assert reverse("admin:login") in response.url
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert AuditEntry.objects.count() == before


def test_a_decided_call_sends_the_person_back_to_its_page(call, decider):
    Call.objects.filter(pk=call.pk).update(status=CallStatus.REFUSED)
    for url in (accept_url(call), refuse_url(call)):
        response = client_of(decider).get(url)
        assert response.status_code == 302
        assert response.url == change_url(call)
        assert page_messages(response) == [DECIDED_MESSAGE]
        assert page_levels(response) == [messages.ERROR]
    response = client_of(decider).post(
        accept_url(call), {"fingerprint": call.compute_fingerprint()}
    )
    assert response.url == change_url(call)
    assert page_messages(response) == [DECIDED_MESSAGE]
    assert page_levels(response) == [messages.ERROR]
    assert last_entry(call).reason_code == ALREADY_DECIDED
    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED


@pytest.mark.parametrize("pk", ["999999"])
def test_an_unknown_call_is_not_found(decider, pk):
    client = client_of(decider)
    for outcome in ("accept", "refuse"):
        url = reverse(f"admin:reststroke_call_{outcome}", args=[pk])
        assert client.get(url).status_code == 404
        assert client.post(url, {"fingerprint": "x"}).status_code == 404


def test_an_unknown_call_is_not_found_before_the_view_permission(tool):
    user = staff("blind", ())
    client = client_of(user)
    for outcome in ("accept", "refuse"):
        url = reverse(f"admin:reststroke_call_{outcome}", args=["999999"])
        assert client.get(url).status_code == 404
        assert client.post(url, {"fingerprint": "x"}).status_code == 404
