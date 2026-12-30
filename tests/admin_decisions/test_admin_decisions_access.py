import pytest
from admin_decisions_helpers import (
    accept_url,
    arrive,
    change_url,
    last_entry,
    page_levels,
    page_messages,
    refuse_url,
)
from django.contrib import messages
from django.contrib.auth.models import Group, Permission
from django.db import connections
from django.test import Client
from django.urls import reverse
from tools import allow_decisions, client_of, person, staff

from reststroke.calls.decisions import ALREADY_DECIDED
from reststroke.models import AuditEntry, Call, Decision, OwnCallRight
from reststroke.rights import (
    NO_RIGHT_TO_DECIDE,
    OWN_CALL_ABOVE_RIGHTS,
    OWN_CALL_RESERVED,
)
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db


NO_RIGHT_MESSAGE = (
    "Vous ne pouvez pas décider cet appel\u00a0: il vous faut un droit qui couvre son "
    "outil et son niveau de sensibilité."
)


DECIDED_MESSAGE = "Cet appel n’attend plus de décision."


DECIDED_CLICK_MESSAGE = (
    "Votre décision n’est pas enregistrée\u00a0: cet appel n’attend plus de décision."
)


OWN_CALL_RESERVED_MESSAGE = (
    "L’outil de cet appel réserve la décision de son propre appel\u00a0: "
    "une autre personne doit la prendre."
)


OWN_CALL_ABOVE_RIGHTS_MESSAGE = (
    "Cet appel est arrivé au-delà des droits de son demandeur\u00a0: "
    "une autre personne doit le décider."
)


def make_requester_staff(requester, decider):
    requester.is_staff = True
    requester.save()
    requester.user_permissions.set(Permission.objects.filter(codename="view_call"))
    requester.groups.set(decider.groups.all())


def reserved_own_call(known, tool, decider):
    make_requester_staff(known, decider)
    OwnCallRight.objects.create(tool=tool, group=Group.objects.create(name="reserved"))
    return arrive()


def own_call_above_the_rights(known, tool, decider):
    call = arrive()
    assert call.rights_class == Call.RightsClass.ABOVE
    make_requester_staff(known, decider)
    return call


@pytest.mark.parametrize(
    ("make_call", "message", "code"),
    [
        (reserved_own_call, OWN_CALL_RESERVED_MESSAGE, OWN_CALL_RESERVED),
        (
            own_call_above_the_rights,
            OWN_CALL_ABOVE_RIGHTS_MESSAGE,
            OWN_CALL_ABOVE_RIGHTS,
        ),
    ],
    ids=["reserved", "above-the-rights"],
)
def test_an_own_call_that_the_requester_may_not_decide_has_no_link_and_its_post_shows_the_message(
    known, tool, decider, make_call, message, code
):
    call = make_call(known, tool, decider)
    client = client_of(known)

    page = client.get(change_url(call)).content.decode()
    assert accept_url(call) not in page
    assert refuse_url(call) not in page
    assert client.get(accept_url(call)).status_code == 403

    response = client.post(
        accept_url(call), {"fingerprint": call.compute_fingerprint()}
    )

    assert response.status_code == 302
    assert page_messages(response) == [message]
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert last_entry(call).reason_code == code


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
    allow_decisions(user, tool)
    client = client_of(user)
    before = AuditEntry.objects.count()
    url = accept_url(call)
    assert client.get(url).status_code == 403
    response = client.post(url, {"fingerprint": call.compute_fingerprint()})
    assert response.status_code == 403
    assert AuditEntry.objects.count() == before
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING


def make_user(kind, tool):
    user = person(kind)
    user.user_permissions.set(Permission.objects.filter(codename="view_call"))
    allow_decisions(user, tool)
    return user


def test_the_pages_refuse_a_user_without_admin_access(call, tool):
    client = Client()
    client.force_login(make_user("non-staff", tool))
    before = AuditEntry.objects.count()
    response = client.post(
        accept_url(call), {"fingerprint": call.compute_fingerprint()}
    )
    assert response.status_code == 302
    assert reverse("admin:login") in response.url
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert AuditEntry.objects.count() == before


def test_a_get_on_a_decided_call_sends_the_person_back_to_its_page(call, decider):
    client_of(decider).post(
        accept_url(call), {"fingerprint": call.compute_fingerprint()}
    )

    response = client_of(decider).get(accept_url(call))

    assert response.status_code == 302
    assert response.url == change_url(call)
    assert page_messages(response) == [DECIDED_MESSAGE]
    assert page_levels(response) == [messages.ERROR]


@pytest.mark.parametrize(
    ("own_click", "level"),
    [(True, messages.SUCCESS), (False, messages.ERROR)],
    ids=["own second click", "click of another person"],
)
def test_a_second_click_on_a_decided_call_is_audited_and_changes_nothing(
    call, decider, tool, own_click, level
):
    data = {"fingerprint": call.compute_fingerprint()}
    client_of(decider).post(accept_url(call), data)
    clicker = decider if own_click else staff("other", ("view_call",))
    if not own_click:
        allow_decisions(clicker, tool)
    text = f"Appel {call.pk} accepté." if own_click else DECIDED_CLICK_MESSAGE
    entries = AuditEntry.objects.filter(call=call).count()

    response = client_of(clicker).post(accept_url(call), data)

    assert response.url == change_url(call)
    assert page_messages(response) == [text]
    assert page_levels(response) == [level]
    assert AuditEntry.objects.filter(call=call).count() == entries + 1
    entry = last_entry(call)
    assert (entry.actor, entry.reason_code) == (clicker, ALREADY_DECIDED)
    assert (entry.old_status, entry.new_status) == (
        CallStatus.ACCEPTED,
        CallStatus.ACCEPTED,
    )
    assert Decision.objects.get(call=call).decided_by == decider


def test_an_unknown_call_is_not_found(decider):
    client = client_of(decider)
    for outcome in ("accept", "refuse"):
        url = reverse(f"admin:reststroke_call_{outcome}", args=["999999"])
        assert client.get(url).status_code == 404
        assert client.post(url, {"fingerprint": "x"}).status_code == 404


def test_an_unknown_call_is_not_found_before_the_view_permission(tool):
    user = staff("blind", ())
    client = client_of(user)
    for outcome in ("accept", "refuse"):
        url = reverse(f"admin:reststroke_call_{outcome}", args=["999999"])
        assert client.get(url).status_code == 404
        assert client.post(url, {"fingerprint": "x"}).status_code == 404
