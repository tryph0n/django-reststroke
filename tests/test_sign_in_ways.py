import logging

import pytest
from django.contrib.auth import SESSION_KEY
from django.test import Client, RequestFactory
from inbox_helpers import arrive, url
from requesters import make_known
from sign_in_checks import (
    BACKENDS,
    CHECK,
    IDP,
    LOCAL,
    LOUD_CHECK,
    RAISING_CHECK,
    SHARED,
)
from tools import person, search_tool

from reststroke.calls.decisions import DecisionRefused, decide
from reststroke.models import AuditEntry, Decision
from reststroke.pages.decision_messages import DECISION_MESSAGES
from reststroke.sign_in_ways import SIGN_IN_WAY_NOT_ALLOWED, sign_in_refusal
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

NOT_ALLOWED_MESSAGE = str(DECISION_MESSAGES[SIGN_IN_WAY_NOT_ALLOWED])


def request_of(backend=None, **session):
    request = RequestFactory().post("/")
    request.session = dict(session)
    if backend is not None:
        request.session["_auth_user_backend"] = backend
    return request


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def call(tool):
    make_known(tool, call_right=False)
    return arrive()


@pytest.fixture
def decider(tool):
    return person("decider", tool)


def client_signed_in(settings, user, backend, **session):
    settings.AUTHENTICATION_BACKENDS = BACKENDS
    client = Client()
    client.force_login(user, backend=backend)
    stored = client.session
    for key, value in session.items():
        stored[key] = value
    stored.save()
    return client


def post_acceptance(client, call):
    page = client.get(url("decision", call))
    fingerprint = page.context["call"].compute_fingerprint()
    return client.post(url("accept", call), {"fingerprint": fingerprint})


@pytest.mark.parametrize(
    ("settings_given", "request_given", "refused"),
    [
        ({}, request_of(LOCAL), False),
        ({}, None, False),
        ({"RESTSTROKE_DECIDING_BACKENDS": [IDP]}, None, False),
        ({"RESTSTROKE_DECIDING_BACKENDS": [IDP]}, request_of(IDP), False),
        ({"RESTSTROKE_DECIDING_BACKENDS": [IDP, LOCAL]}, request_of(LOCAL), False),
        ({"RESTSTROKE_DECIDING_BACKENDS": [IDP]}, request_of(LOCAL), True),
        ({"RESTSTROKE_DECIDING_BACKENDS": [IDP]}, request_of(), True),
        ({"RESTSTROKE_DECIDING_CHECK": CHECK}, request_of(SHARED, way="idp"), False),
        ({"RESTSTROKE_DECIDING_CHECK": CHECK}, request_of(SHARED, way="local"), True),
        ({"RESTSTROKE_DECIDING_CHECK": CHECK}, request_of(SHARED), True),
        ({"RESTSTROKE_DECIDING_CHECK": RAISING_CHECK}, request_of(IDP), True),
        ({"RESTSTROKE_DECIDING_CHECK": LOUD_CHECK}, request_of(IDP), True),
        (
            {"RESTSTROKE_DECIDING_CHECK": "sign_in_checks.missing"},
            request_of(IDP),
            True,
        ),
        (
            {
                "RESTSTROKE_DECIDING_BACKENDS": [SHARED],
                "RESTSTROKE_DECIDING_CHECK": CHECK,
            },
            request_of(SHARED, way="local"),
            True,
        ),
        (
            {
                "RESTSTROKE_DECIDING_BACKENDS": [SHARED],
                "RESTSTROKE_DECIDING_CHECK": CHECK,
            },
            request_of(SHARED, way="idp"),
            False,
        ),
        (
            {"RESTSTROKE_DECIDING_BACKENDS": [IDP], "RESTSTROKE_DECIDING_CHECK": CHECK},
            request_of(SHARED, way="idp"),
            True,
        ),
    ],
)
def test_the_sign_in_way_of_the_request_may_decide_or_not(
    settings, settings_given, request_given, refused
):
    for name, value in settings_given.items():
        setattr(settings, name, value)

    expected = SIGN_IN_WAY_NOT_ALLOWED if refused else None
    assert sign_in_refusal(request_given) == expected


def test_an_error_of_the_check_of_the_host_is_logged_with_its_type_only(
    settings, caplog
):
    settings.RESTSTROKE_DECIDING_CHECK = RAISING_CHECK
    with caplog.at_level(logging.WARNING):
        assert sign_in_refusal(request_of(IDP)) == SIGN_IN_WAY_NOT_ALLOWED

    assert "RuntimeError" in caplog.text
    assert "identity provider is down" not in caplog.text


@pytest.mark.parametrize("superuser", [False, True])
def test_decide_refuses_a_way_that_is_not_named_and_writes_an_audit_entry(
    settings, call, decider, superuser
):
    settings.RESTSTROKE_DECIDING_BACKENDS = [IDP]
    decider.is_superuser = superuser
    decider.save()
    entries_before = AuditEntry.objects.count()

    with pytest.raises(DecisionRefused) as refused:
        decide(
            call,
            decider,
            Decision.Outcome.ACCEPTED,
            fingerprint=call.compute_fingerprint(),
            request=request_of(LOCAL),
        )

    assert refused.value.reason_code == SIGN_IN_WAY_NOT_ALLOWED
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    assert AuditEntry.objects.count() == entries_before + 1
    entry = AuditEntry.objects.filter(call=call).last()
    assert (entry.reason_code, entry.person, entry.actor) == (
        SIGN_IN_WAY_NOT_ALLOWED,
        decider,
        decider,
    )


def test_decide_with_no_request_works_with_the_setting_on(settings, call, decider):
    settings.RESTSTROKE_DECIDING_BACKENDS = [IDP]

    decide(
        call,
        decider,
        Decision.Outcome.ACCEPTED,
        fingerprint=call.compute_fingerprint(),
    )

    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED


def test_a_person_who_has_no_right_gets_the_right_refusal_before_the_sign_in_way(
    settings, call, tool
):
    settings.RESTSTROKE_DECIDING_BACKENDS = [IDP]
    stranger = person("stranger")

    with pytest.raises(DecisionRefused) as refused:
        decide(
            call,
            stranger,
            Decision.Outcome.ACCEPTED,
            fingerprint=call.compute_fingerprint(),
            request=request_of(LOCAL),
        )

    assert refused.value.reason_code != SIGN_IN_WAY_NOT_ALLOWED


@pytest.mark.parametrize(
    ("backend", "session", "settings_given", "decided"),
    [
        (IDP, {}, {"RESTSTROKE_DECIDING_BACKENDS": [IDP]}, True),
        (LOCAL, {}, {"RESTSTROKE_DECIDING_BACKENDS": [IDP]}, False),
        (LOCAL, {}, {}, True),
        (SHARED, {"way": "idp"}, {"RESTSTROKE_DECIDING_CHECK": CHECK}, True),
        (SHARED, {"way": "local"}, {"RESTSTROKE_DECIDING_CHECK": CHECK}, False),
        (SHARED, {}, {"RESTSTROKE_DECIDING_CHECK": RAISING_CHECK}, False),
    ],
)
def test_the_inbox_decides_only_for_a_way_that_the_host_names(
    settings, call, decider, backend, session, settings_given, decided
):
    for name, value in settings_given.items():
        setattr(settings, name, value)
    client = client_signed_in(settings, decider, backend, **session)
    assert client.session[SESSION_KEY] == str(decider.pk)

    response = post_acceptance(client, call)

    assert response.status_code == 302
    call.refresh_from_db()
    if decided:
        assert call.status == CallStatus.ACCEPTED
        assert Decision.objects.get().decided_by == decider
        return
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    entry = AuditEntry.objects.filter(call=call).last()
    assert entry.reason_code == SIGN_IN_WAY_NOT_ALLOWED
    messages = [str(m) for m in response.wsgi_request._messages]
    assert messages == [NOT_ALLOWED_MESSAGE]


def test_the_inbox_refusal_by_a_way_that_is_not_named_keeps_the_call_waiting(
    settings, call, decider
):
    settings.RESTSTROKE_DECIDING_BACKENDS = [IDP]
    client = client_signed_in(settings, decider, LOCAL)

    response = client.post(
        url("refuse", call),
        {"fingerprint": call.compute_fingerprint(), "reason": "Out of scope"},
    )

    assert response.status_code == 302
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    assert AuditEntry.objects.filter(call=call).last().reason_code == (
        SIGN_IN_WAY_NOT_ALLOWED
    )
