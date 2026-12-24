"""A session whose sign-in way the host does not name opens no page of the inbox (#744)."""

import re

import pytest
from django.contrib.auth.models import Group, Permission
from django.db import connections
from django.test import Client
from django.urls import reverse
from inbox_helpers import arrive, url
from proposal_calls import decided_call
from requesters import make_known
from sign_in_checks import (
    IDP,
    LOCAL,
    MISSING,
    RAISING_CHECK,
    signed_in_client,
    the_page,
)
from tools import person, search_tool, superuser

import reststroke.inbox_urls
from reststroke.models import (
    AgentStateEntry,
    AuditEntry,
    Call,
    Decision,
    NotificationChoice,
    Rule,
    RuleRight,
    WaitingRuleText,
)
from reststroke.pages.decision_view import SHOW_NEW_CONTENT
from reststroke.rights import NO_RIGHT_TO_DECIDE
from reststroke.rules.personal import make_personal_rule
from reststroke.sign_in_ways import SIGN_IN_WAY_NOT_ALLOWED
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db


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
def other():
    return person("other")


@pytest.fixture
def barred(settings, decider):
    """A client of a decider who signed in locally, when only the IDP may open pages."""
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    return signed_in_client(settings, decider, LOCAL)


def routes():
    """Yield the name of each route of the inbox and the names of its URL arguments."""
    for pattern in reststroke.inbox_urls.urlpatterns:
        yield pattern.name, sorted(pattern.pattern.converters)


ROUTES = list(routes())


def route_url(name, arguments, ids):
    return reverse(f"reststroke_inbox:{name}", kwargs={a: ids[a] for a in arguments})


def ids_of(call, rule, other):
    return {
        "call_id": call.pk,
        "tool_id": call.tool_id,
        "rule_id": rule.pk,
        "person_id": other.pk,
    }


def test_the_walk_knows_each_route_of_the_inbox():
    names = {name for name, _ in ROUTES}

    assert {"list", "decision", "accept", "refuse", "write_proposed_rule"} <= names


@pytest.fixture
def reference(barred):
    """The 403 page for a call that does not exist: the one page of every refusal."""
    return the_page(barred.get(reverse("reststroke_inbox:decision", args=[MISSING])))


def test_the_403_page_shows_no_tab_and_no_data_of_reststroke(reference, call, other):
    assert "reststroke-tabs" not in reference
    for shown in (
        call.tool.name,
        call.agent.name,
        other.get_username(),
        call.compute_fingerprint(),
    ):
        assert shown not in reference


def test_every_route_of_the_inbox_gives_the_reference_page(
    barred, reference, call, decider, other
):
    rule = make_personal_rule(decider, call.tool)
    ids = ids_of(call, rule, other)

    wrong = []
    for name, arguments in ROUTES:
        response = barred.get(route_url(name, arguments, ids))
        if response.status_code != 403 or the_page(response) != reference:
            wrong.append(name)

    assert wrong == []


def test_a_decision_post_for_a_missing_call_gives_the_reference_page(barred, reference):
    response = barred.post(
        reverse("reststroke_inbox:accept", args=[MISSING]),
        {"fingerprint": "f", "reason": "No"},
    )

    assert response.status_code == 403
    assert the_page(response) == reference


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
    settings, call, decider, other, name, arguments
):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    rule = make_personal_rule(decider, call.tool)
    ids = ids_of(call, rule, other)

    response = Client().get(route_url(name, arguments, ids))

    assert response.status_code == 302
    assert response["Location"].startswith(reverse("login"))


@pytest.fixture
def proposal_writer(decider, call):
    """Make ``decider`` able to write the rule of a proposal that holds."""
    group = Group.objects.create(name="rule-writers")
    RuleRight.objects.create(tool=call.tool, group=group)
    decider.groups.add(group)
    decider.user_permissions.add(Permission.objects.get(codename="add_rule"))
    for minutes in (0, 10):
        decided_call(call.tool, {"q": "a"}, "accept", minutes=minutes)


@pytest.mark.parametrize(
    ("target", "data"),
    [
        ("remove_rule", {}),
        ("write_proposed_rule", {"effect": "accept", "argument": "q", "value": "a"}),
        ("notifications", {"every_event": "on"}),
        ("stop_agent", {}),
    ],
)
def test_a_post_that_writes_a_rule_removes_one_or_saves_a_choice_changes_nothing(
    barred, proposal_writer, call, decider, target, data
):
    own = make_personal_rule(decider, call.tool)
    rules_before = set(Rule.objects.values_list("pk", flat=True))
    arguments = {
        "remove_rule": [own.pk],
        "write_proposed_rule": [call.tool_id],
        "notifications": [],
        "stop_agent": [call.pk],
    }[target]

    response = barred.post(reverse(f"reststroke_inbox:{target}", args=arguments), data)

    assert response.status_code == 403
    assert set(Rule.objects.values_list("pk", flat=True)) == rules_before
    assert not WaitingRuleText.objects.exclude(rule=own).exists()
    assert not NotificationChoice.objects.exists()
    assert not AgentStateEntry.objects.exists()
    call.refresh_from_db()
    assert call.agent.is_active


@pytest.mark.parametrize(
    ("holder", "name", "data", "atomic"),
    [
        ("decider", "accept", {"personal_rule": "on"}, False),
        ("decider", "refuse", {"reason": "No, the query is wrong"}, False),
        ("stranger", "accept", {"personal_rule": "on"}, False),
        ("stranger", "refuse", {"reason": "No, the query is wrong"}, False),
        ("decider", "accept", {"personal_rule": "on"}, True),
    ],
    ids=[
        "decider accepts",
        "decider refuses",
        "stranger accepts",
        "stranger refuses",
        "decider accepts with atomic requests",
    ],
)
def test_a_decision_from_a_barred_session_changes_nothing_and_is_audited(
    settings, monkeypatch, call, decider, holder, name, data, atomic
):
    if atomic:
        monkeypatch.setitem(connections.settings["default"], "ATOMIC_REQUESTS", True)
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    user = decider if holder == "decider" else person("stranger")
    client = signed_in_client(settings, user, LOCAL)
    entries_before = AuditEntry.objects.filter(call=call).count()

    response = client.post(
        url(name, call), {"fingerprint": call.compute_fingerprint(), **data}
    )

    assert response.status_code == 403
    assert the_page(response) == the_page(
        client.get(reverse("reststroke_inbox:decision", args=[MISSING]))
    )
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    assert not Rule.objects.exists()
    entries = AuditEntry.objects.filter(call=call)
    assert entries.count() == entries_before + 1
    entry = entries.last()
    expected = SIGN_IN_WAY_NOT_ALLOWED if holder == "decider" else NO_RIGHT_TO_DECIDE
    assert (entry.reason_code, entry.person) == (expected, user)


@pytest.mark.parametrize(
    "data",
    [{}, {SHOW_NEW_CONTENT: "1"}],
    ids=["no reason", "new content"],
)
def test_a_refusal_with_no_valid_reason_and_the_new_content_button_show_no_call(
    barred, reference, call, data
):
    response = barred.post(
        url("refuse", call), {"fingerprint": call.compute_fingerprint(), **data}
    )

    assert response.status_code == 403
    assert the_page(response) == reference
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()


def test_a_way_refused_after_the_lock_gets_the_403_not_a_redirect(
    settings, call, decider
):
    settings.RESTSTROKE_PERSON_SIGN_IN_CHECK = (
        "sign_in_checks.true_at_the_first_call_only"
    )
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


def test_a_session_with_an_allowed_way_opens_the_pages(settings, call, decider):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    client = signed_in_client(settings, decider, IDP)

    assert client.get(reverse("reststroke_inbox:list")).status_code == 200
    assert client.get(url("decision", call)).status_code == 200


def test_a_missing_call_gets_the_404_page_for_an_allowed_way(settings, decider):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    client = signed_in_client(settings, decider, IDP)

    response = client.get(reverse("reststroke_inbox:decision", args=[MISSING]))

    assert response.status_code == 404


def removed_by_the_purge(*args, **kwargs):
    raise Call.DoesNotExist


@pytest.mark.parametrize(
    ("route", "module"),
    [
        ("reststroke_inbox:accept", "reststroke.pages.inbox"),
        ("admin:reststroke_call_accept", "reststroke.admin.calls"),
    ],
    ids=["inbox", "admin"],
)
def test_a_call_removed_by_the_purge_during_a_barred_decision_gives_the_reference_page(
    settings, monkeypatch, call, route, module
):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    client = signed_in_client(settings, superuser("root"), LOCAL)
    reference = the_page(client.get(reverse(route, args=[MISSING])))
    monkeypatch.setattr(f"{module}.decide", removed_by_the_purge)

    response = client.post(
        reverse(route, args=[call.pk]), {"fingerprint": call.compute_fingerprint()}
    )

    assert response.status_code == 403
    assert the_page(response) == reference
