"""A session whose sign-in way the host does not name opens no page of the inbox (#744)."""

import re

import pytest
from django.contrib.auth.models import Permission
from django.db import connections
from django.test import Client
from django.urls import reverse
from inbox_helpers import arrive, url
from requesters import make_known
from sign_in_checks import (
    FIRST_ANSWERS,
    IDP,
    LOCAL,
    RAISING_CHECK,
    signed_in_client,
)
from tools import person, search_tool, superuser

import reststroke.inbox_urls
from reststroke.models import (
    AgentStateEntry,
    AuditEntry,
    Decision,
    NotificationChoice,
    Rule,
)
from reststroke.pages.decision_view import SHOW_NEW_CONTENT
from reststroke.rights import NO_RIGHT_TO_DECIDE
from reststroke.rules.personal import make_personal_rule
from reststroke.sign_in_ways import SIGN_IN_WAY_NOT_ALLOWED
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

MISSING = 987654
CSRF_FIELD = re.compile(r'name="csrfmiddlewaretoken" value="[^"]*"')


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def call(tool):
    make_known(tool, call_right=False)
    return arrive()


@pytest.fixture
def decider(tool):
    user = person("decider", tool)
    user.user_permissions.add(Permission.objects.get(codename="stop_agent"))
    return user


@pytest.fixture
def barred(settings, decider):
    """A client of a decider who signed in locally, when only the IDP may open pages."""
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    return signed_in_client(settings, decider, LOCAL)


def the_page(response):
    return CSRF_FIELD.sub("", response.content.decode())


def routes():
    """Yield the name of each route of the inbox and the names of its URL arguments."""
    for pattern in reststroke.inbox_urls.urlpatterns:
        yield pattern.name, sorted(pattern.pattern.converters)


ROUTES = list(routes())


def route_url(name, arguments, ids):
    return reverse(f"reststroke_inbox:{name}", kwargs={a: ids[a] for a in arguments})


def ids_of(call, rule, owner, exists):
    if not exists:
        return dict.fromkeys(("call_id", "tool_id", "rule_id", "person_id"), MISSING)
    return {
        "call_id": call.pk,
        "tool_id": call.tool_id,
        "rule_id": rule.pk,
        "person_id": owner.pk,
    }


def test_the_walk_knows_each_route_of_the_inbox():
    names = {name for name, _ in ROUTES}

    assert {"list", "decision", "accept", "refuse", "write_proposed_rule"} <= names


@pytest.mark.parametrize("exists", [True, False], ids=["exists", "missing"])
@pytest.mark.parametrize("method", ["get", "post"])
@pytest.mark.parametrize(("name", "arguments"), ROUTES, ids=[n for n, _ in ROUTES])
def test_each_route_gives_the_403_page_and_no_data_of_reststroke(
    barred, call, decider, name, arguments, method, exists
):
    rule = make_personal_rule(decider, call.tool)
    ids = ids_of(call, rule, decider, exists)

    response = getattr(barred, method)(route_url(name, arguments, ids))

    assert response.status_code == 403
    page = the_page(response)
    assert "reststroke-tabs" not in page
    assert call.tool.name not in page
    assert call.compute_fingerprint() not in page


def test_the_403_page_is_the_same_for_a_call_that_exists_and_one_that_does_not(
    barred, call
):
    here = barred.get(url("decision", call))
    gone = barred.get(reverse("reststroke_inbox:decision", args=[MISSING]))

    assert the_page(here) == the_page(gone)


def test_the_403_page_is_the_same_for_a_person_with_no_right(settings, call, decider):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    client = signed_in_client(settings, decider, LOCAL)
    with_right = the_page(client.get(url("decision", call)))

    decider.groups.clear()

    assert the_page(client.get(url("decision", call))) == with_right


def test_the_403_page_says_why_in_french_and_offers_the_sign_out(barred, call):
    response = barred.get(url("decision", call))

    page = response.content.decode()
    assert "n’ouvre pas ces pages" in page
    assert re.search(r'<form method="post" action="/accounts/logout/">', page)
    assert "Location" not in response.headers
    assert "no-store" in response.headers["Cache-Control"]


@pytest.mark.parametrize(("name", "arguments"), ROUTES, ids=[n for n, _ in ROUTES])
def test_a_person_who_is_not_signed_in_goes_to_the_sign_in(
    settings, call, decider, name, arguments
):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    rule = make_personal_rule(decider, call.tool)
    ids = ids_of(call, rule, decider, True)

    response = Client().get(route_url(name, arguments, ids))

    assert response.status_code == 302
    assert response["Location"].startswith(reverse("login"))


def test_a_post_that_writes_a_rule_removes_one_or_saves_a_choice_changes_nothing(
    barred, call, decider
):
    own = make_personal_rule(decider, call.tool)
    rules_before = set(Rule.objects.values_list("pk", flat=True))
    posts = [
        reverse("reststroke_inbox:remove_rule", args=[own.pk]),
        reverse("reststroke_inbox:write_proposed_rule", args=[call.tool_id]),
        reverse("reststroke_inbox:notifications"),
        url("stop_agent", call),
    ]

    for target in posts:
        response = barred.post(target, {"every_event": "on", "rule": "1"})
        assert response.status_code == 403

    assert set(Rule.objects.values_list("pk", flat=True)) == rules_before
    assert not NotificationChoice.objects.exists()
    assert not AgentStateEntry.objects.exists()
    call.refresh_from_db()
    assert call.agent.is_active


@pytest.mark.parametrize("atomic", [False, True], ids=["plain", "atomic requests"])
@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("accept", {"personal_rule": "on"}),
        ("refuse", {"reason": "No, the query is wrong"}),
    ],
)
@pytest.mark.parametrize("holder", ["decider", "stranger", "superuser"])
def test_a_decision_from_a_barred_session_changes_nothing_and_is_audited(
    settings, monkeypatch, call, name, data, atomic, holder
):
    if atomic:
        monkeypatch.setitem(connections.settings["default"], "ATOMIC_REQUESTS", True)
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    user = {
        "decider": lambda: person("decider2", call.tool),
        "stranger": lambda: person("stranger"),
        "superuser": lambda: superuser("root"),
    }[holder]()
    client = signed_in_client(settings, user, LOCAL)
    entries_before = AuditEntry.objects.filter(call=call).count()

    response = client.post(
        url(name, call), {"fingerprint": call.compute_fingerprint(), **data}
    )

    assert response.status_code == 403
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    assert not Rule.objects.exists()
    entries = AuditEntry.objects.filter(call=call)
    assert entries.count() == entries_before + 1
    entry = entries.last()
    expected = SIGN_IN_WAY_NOT_ALLOWED if holder != "stranger" else NO_RIGHT_TO_DECIDE
    assert (entry.reason_code, entry.person) == (expected, user)


@pytest.mark.parametrize(
    "data",
    [{}, {"reason": ""}, {SHOW_NEW_CONTENT: "1"}],
    ids=["no reason", "empty reason", "new content"],
)
def test_a_refusal_with_no_valid_reason_and_the_new_content_button_show_no_call(
    barred, call, data
):
    response = barred.post(
        url("refuse", call), {"fingerprint": call.compute_fingerprint(), **data}
    )

    assert response.status_code == 403
    assert call.tool.name not in response.content.decode()
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()


def test_a_way_that_changes_between_the_page_and_the_lock_gets_the_403(
    settings, call, decider
):
    settings.RESTSTROKE_PERSON_SIGN_IN_CHECK = (
        "sign_in_checks.true_at_the_first_call_only"
    )
    FIRST_ANSWERS.clear()
    client = signed_in_client(settings, decider, LOCAL)

    response = client.post(url("accept", call), {"fingerprint": "stale"})

    assert response.status_code == 403
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()


def test_an_error_of_the_check_of_the_host_gives_the_403(settings, call, decider):
    settings.RESTSTROKE_PERSON_SIGN_IN_CHECK = RAISING_CHECK
    client = signed_in_client(settings, decider, LOCAL)

    assert client.get(reverse("reststroke_inbox:list")).status_code == 403
    assert client.get(url("decision", call)).status_code == 403


def test_a_superuser_of_a_barred_session_gets_the_403(settings, call):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    client = signed_in_client(settings, superuser("root"), LOCAL)

    assert client.get(reverse("reststroke_inbox:list")).status_code == 403
    assert client.get(reverse("reststroke_inbox:rules")).status_code == 403


def test_a_session_with_an_allowed_way_opens_the_pages_and_decides(
    settings, call, decider
):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    client = signed_in_client(settings, decider, IDP)

    assert client.get(reverse("reststroke_inbox:list")).status_code == 200
    page = client.get(url("decision", call))
    assert page.status_code == 200
    response = client.post(
        url("accept", call), {"fingerprint": page.context["call"].compute_fingerprint()}
    )

    assert response.status_code == 302
    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED


def test_a_missing_call_gets_the_404_page_for_an_allowed_way(settings, decider):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    client = signed_in_client(settings, decider, IDP)

    response = client.get(reverse("reststroke_inbox:decision", args=[MISSING]))

    assert response.status_code == 404
