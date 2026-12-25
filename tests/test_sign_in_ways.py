import logging

import pytest
from django.contrib.admin import AdminSite
from django.contrib.auth import SESSION_KEY
from django.test import RequestFactory
from django.urls import ResolverMatch, resolve, reverse
from inbox_helpers import arrive, url
from requesters import make_known
from sign_in_checks import (
    BROKEN_DB_CHECK,
    CHECK,
    IDP,
    LOCAL,
    LOUD_CHECK,
    RAISING_CHECK,
    SHARED,
    signed_in_client,
)
from tools import person, search_tool

from reststroke.calls.decisions import DecisionRefused, decide
from reststroke.models import AuditEntry, Decision
from reststroke.rights import NO_RIGHT_TO_DECIDE
from reststroke.sign_in_ways import (
    SIGN_IN_WAY_NOT_ALLOWED,
    sign_in_allowed,
    sign_in_allowed_in_admin,
)
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db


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


def post_acceptance(client, call):
    page = client.get(url("decision", call))
    fingerprint = page.context["call"].compute_fingerprint()
    return client.post(url("accept", call), {"fingerprint": fingerprint})


@pytest.mark.parametrize(
    ("settings_given", "request_given", "allowed"),
    [
        ({}, request_of(LOCAL), True),
        ({"RESTSTROKE_PERSON_SIGN_IN_BACKENDS": [IDP]}, None, False),
        ({"RESTSTROKE_PERSON_SIGN_IN_CHECK": CHECK}, None, False),
        ({"RESTSTROKE_PERSON_SIGN_IN_BACKENDS": [IDP]}, request_of(IDP), True),
        ({"RESTSTROKE_PERSON_SIGN_IN_BACKENDS": [IDP]}, request_of(LOCAL), False),
        ({"RESTSTROKE_PERSON_SIGN_IN_BACKENDS": [IDP]}, request_of(), False),
        (
            {"RESTSTROKE_PERSON_SIGN_IN_CHECK": CHECK},
            request_of(SHARED, way="idp"),
            True,
        ),
        (
            {"RESTSTROKE_PERSON_SIGN_IN_CHECK": CHECK},
            request_of(SHARED, way="local"),
            False,
        ),
        ({"RESTSTROKE_PERSON_SIGN_IN_CHECK": RAISING_CHECK}, request_of(IDP), False),
        ({"RESTSTROKE_PERSON_SIGN_IN_CHECK": LOUD_CHECK}, request_of(IDP), False),
        (
            {"RESTSTROKE_PERSON_SIGN_IN_CHECK": "sign_in_checks.missing"},
            request_of(IDP),
            False,
        ),
        (
            {
                "RESTSTROKE_PERSON_SIGN_IN_BACKENDS": [SHARED],
                "RESTSTROKE_PERSON_SIGN_IN_CHECK": CHECK,
            },
            request_of(SHARED, way="local"),
            False,
        ),
        (
            {
                "RESTSTROKE_PERSON_SIGN_IN_BACKENDS": [SHARED],
                "RESTSTROKE_PERSON_SIGN_IN_CHECK": CHECK,
            },
            request_of(SHARED, way="idp"),
            True,
        ),
        (
            {
                "RESTSTROKE_PERSON_SIGN_IN_BACKENDS": [IDP],
                "RESTSTROKE_PERSON_SIGN_IN_CHECK": CHECK,
            },
            request_of(SHARED, way="idp"),
            False,
        ),
    ],
)
def test_the_sign_in_way_of_the_request_opens_the_pages_or_not(
    settings, settings_given, request_given, allowed
):
    for name, value in settings_given.items():
        setattr(settings, name, value)

    assert sign_in_allowed(request_given) is allowed


def test_an_error_of_the_check_of_the_host_is_logged_with_its_type_only(
    settings, caplog
):
    settings.RESTSTROKE_PERSON_SIGN_IN_CHECK = RAISING_CHECK
    with caplog.at_level(logging.WARNING):
        assert sign_in_allowed(request_of(IDP)) is False

    assert "RuntimeError" in caplog.text
    assert "identity provider is down" not in caplog.text


@pytest.mark.parametrize("superuser", [False, True])
def test_decide_refuses_a_way_that_is_not_named_and_writes_an_audit_entry(
    settings, call, decider, superuser
):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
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


def test_decide_with_no_request_refuses_when_a_setting_is_on(settings, call, decider):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]

    with pytest.raises(DecisionRefused) as refused:
        decide(
            call,
            decider,
            Decision.Outcome.ACCEPTED,
            fingerprint=call.compute_fingerprint(),
        )

    assert refused.value.reason_code == SIGN_IN_WAY_NOT_ALLOWED


def test_a_check_that_breaks_the_transaction_refuses_and_still_audits(
    settings, call, decider
):
    settings.RESTSTROKE_PERSON_SIGN_IN_CHECK = BROKEN_DB_CHECK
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
    assert AuditEntry.objects.count() == entries_before + 1


def test_a_person_who_has_no_right_gets_the_right_refusal_before_the_sign_in_way(
    settings, call
):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    stranger = person("stranger")

    with pytest.raises(DecisionRefused) as refused:
        decide(
            call,
            stranger,
            Decision.Outcome.ACCEPTED,
            fingerprint=call.compute_fingerprint(),
            request=request_of(LOCAL),
        )

    assert refused.value.reason_code == NO_RIGHT_TO_DECIDE


def test_the_inbox_accepts_for_a_way_that_the_host_names(settings, call, decider):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    client = signed_in_client(settings, decider, IDP)
    assert client.session[SESSION_KEY] == str(decider.pk)

    response = post_acceptance(client, call)

    assert response.status_code == 302
    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED
    assert Decision.objects.get().decided_by == decider


def host_view(request):
    raise AssertionError("not called")


def resolved(name):
    return resolve(reverse(name, args=[1]))


@pytest.mark.parametrize(
    ("match", "site", "allowed"),
    [
        (None, "admin", False),
        (lambda: resolved("admin:reststroke_call_accept"), "admin", True),
        (lambda: resolved("admin:reststroke_call_refuse"), "admin", True),
        (lambda: resolved("admin:reststroke_call_state"), "admin", False),
        (lambda: resolved("admin:reststroke_call_accept"), "other", False),
        (
            lambda: ResolverMatch(
                host_view,
                (),
                {},
                url_name="reststroke_call_accept",
                namespaces=["admin"],
            ),
            "admin",
            False,
        ),
    ],
    ids=[
        "no resolved url",
        "accept",
        "refuse",
        "state url",
        "another site",
        "host view with the same name",
    ],
)
def test_the_admin_site_of_the_recipe_lets_through_only_the_views_that_check_the_way(
    settings, match, site, allowed
):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    request = request_of(LOCAL)
    request.resolver_match = match() if match else None

    assert sign_in_allowed_in_admin(request, AdminSite(name=site)) is allowed
