"""A session whose sign-in way the host does not name opens no admin page of reststroke (#744)."""

import re
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.contrib import admin
from django.contrib.auth import BACKEND_SESSION_KEY
from django.contrib.auth.models import Group
from django.core.exceptions import ImproperlyConfigured
from django.test import Client, RequestFactory
from django.urls import URLPattern, get_resolver, include, path, reverse
from inbox_helpers import arrive
from requesters import make_known
from rules import hidden_fields, waiting_rule
from sign_in_checks import (
    CALLS,
    COUNTING_CHECK,
    IDP,
    LOCAL,
    MISSING,
    signed_in_client,
    the_page,
)
from tools import person, search_tool, superuser, tool_form_data

from reststroke.admin import ToolAdmin
from reststroke.models import (
    Agent,
    AuditEntry,
    Call,
    NotificationChoice,
    Rule,
    RuleRight,
    Tool,
)
from reststroke.tools.definitions import store_definitions

pytestmark = pytest.mark.django_db

PLACEHOLDER = re.compile(r"<(?:\w+:)?\w+>")
MODEL_ROUTE = re.compile(r"^admin/reststroke/(?P<model>\w+)/")


def reststroke_admin_routes():
    """Return each route of the admin of the models of reststroke, as the resolver has it."""
    found = []

    def walk(patterns, prefix):
        for pattern in patterns:
            route = prefix + str(pattern.pattern)
            if isinstance(pattern, URLPattern):
                if MODEL_ROUTE.match(route):
                    found.append(route)
            else:
                walk(pattern.url_patterns, route)

    walk(get_resolver().url_patterns, "")
    return found


ROUTES = reststroke_admin_routes()


@pytest.fixture
def world(settings):
    tool = search_tool()
    make_known(tool, call_right=False)
    call = arrive()
    boss = superuser("boss")
    rule = waiting_rule(tool)
    choice = NotificationChoice.objects.create(person=boss, events=["call_waiting"])
    to_review = Tool.objects.create(server="docs", name="fetch", sends_data_out=False)
    store_definitions("docs", {"fetch": {"description": "Fetches."}})
    to_review.refresh_from_db()
    group = Group.objects.create(name="rule-writers")
    RuleRight.objects.create(tool=to_review, group=group)
    boss.groups.add(group)
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    return SimpleNamespace(
        tool=tool,
        call=call,
        boss=boss,
        rule=rule,
        choice=choice,
        to_review=to_review,
        agent=call.agent,
        barred=signed_in_client(settings, boss, LOCAL),
        allowed=signed_in_client(settings, boss, IDP),
    )


@pytest.fixture
def reference(world):
    """The 403 page for a call that does not exist: the one page of every refusal."""
    missing = reverse("admin:reststroke_call_change", args=[MISSING])
    return the_page(world.barred.get(missing))


def id_in(route):
    """Return the URL of ``route`` with the id of a row of its model, or an id that does not exist."""
    model = apps.get_model("reststroke", MODEL_ROUTE.match(route)["model"])
    row = model._base_manager.order_by("pk").first()
    return "/" + PLACEHOLDER.sub(str(row.pk if row else MISSING), route)


def test_the_walk_knows_the_pages_of_the_admin_of_reststroke():
    routes = " ".join(ROUTES)

    for page in ("call/<path:object_id>/accept/", "rule/<path:object_id>/activate/"):
        assert page in routes
    assert "tool/<path:object_id>/review/" in routes
    assert "agent/<path:object_id>/key/" in routes
    assert "call/<path:object_id>/state/" in routes
    assert "call/<path:object_id>/delete/" in routes
    assert len(ROUTES) > 100


def test_the_rows_that_the_walk_asks_for_exist(world):
    for model in (Call, Tool, Agent, Rule, AuditEntry, NotificationChoice):
        assert model._base_manager.exists()


def test_the_403_page_shows_no_data_of_reststroke(reference, world):
    assert "reststroke-tabs" not in reference
    for shown in (
        world.tool.name,
        world.call.agent.name,
        world.call.compute_fingerprint(),
    ):
        assert shown not in reference


def test_every_admin_url_of_reststroke_gives_the_reference_page(world, reference):
    wrong = []
    for route in ROUTES:
        response = world.barred.get(id_in(route))
        if response.status_code != 403 or the_page(response) != reference:
            wrong.append(route)

    assert wrong == []


@pytest.mark.parametrize(("name", "method"), [("change", "get"), ("accept", "post")])
def test_the_page_of_a_missing_call_gives_the_reference_page(
    world, reference, name, method
):
    response = getattr(world.barred, method)(
        reverse(f"admin:reststroke_call_{name}", args=[MISSING])
    )

    assert response.status_code == 403
    assert the_page(response) == reference


WRITES = {
    "activates a rule": (
        lambda w: reverse("admin:reststroke_rule_activate", args=[w.rule.pk]),
        lambda w: hidden_fields(w.rule),
        lambda w: Rule.objects.get(pk=w.rule.pk).in_force_id,
    ),
    "reviews a tool": (
        lambda w: reverse("admin:reststroke_tool_review", args=[w.to_review.pk]),
        lambda w: {"fingerprint": w.to_review.definition_fingerprint()},
        lambda w: Tool.objects.get(pk=w.to_review.pk).reviewed_fingerprint,
    ),
    "makes an agent key": (
        lambda w: reverse("admin:reststroke_agent_key", args=[w.agent.pk]),
        lambda w: {},
        lambda w: Agent.objects.get(pk=w.agent.pk).key_hash,
    ),
    "adds an object": (
        lambda w: reverse("admin:reststroke_agent_add"),
        lambda w: {"name": "helper", "is_active": "on", "purpose": "Helps"},
        lambda w: Agent.objects.count(),
    ),
    "changes an object": (
        lambda w: reverse("admin:reststroke_tool_change", args=[w.tool.pk]),
        lambda w: tool_form_data(approvals_needed=2),
        lambda w: Tool.objects.get(pk=w.tool.pk).approvals_needed,
    ),
    "deletes an object": (
        lambda w: reverse(
            "admin:reststroke_notificationchoice_delete", args=[w.choice.pk]
        ),
        lambda w: {"post": "yes"},
        lambda w: NotificationChoice.objects.count(),
    ),
    "runs an action of a list": (
        lambda w: reverse("admin:reststroke_notificationchoice_changelist"),
        lambda w: {
            "action": "delete_selected",
            "_selected_action": [w.choice.pk],
            "post": "yes",
        },
        lambda w: NotificationChoice.objects.count(),
    ),
}


@pytest.mark.parametrize("write", WRITES)
def test_a_write_from_a_barred_session_changes_nothing_and_an_allowed_one_does(
    world, write
):
    url, data, state = (get(world) for get in WRITES[write])
    before = state

    refused = world.barred.post(url, data)
    unchanged = WRITES[write][2](world)
    done = world.allowed.post(url, data)

    assert refused.status_code == 403
    assert unchanged == before
    assert done.status_code in (200, 302)
    assert WRITES[write][2](world) != before


def test_the_index_the_menu_and_the_app_page_list_no_model_of_reststroke(world):
    group_list = reverse("admin:auth_group_changelist")

    for client, listed in ((world.barred, False), (world.allowed, True)):
        index = client.get(reverse("admin:index")).content.decode()
        menu = client.get(group_list).content.decode()
        app_page = client.get(reverse("admin:app_list", args=["reststroke"]))
        for page in (index, menu):
            assert ("/admin/reststroke/" in page) is listed
            assert "/admin/testproject/user/" in page
        assert app_page.status_code == (200 if listed else 404)


def test_the_autocomplete_lists_no_object_of_reststroke(world):
    query = {
        "app_label": "reststroke",
        "model_name": "auditentry",
        "field_name": "call",
        "term": "",
    }

    refused = world.barred.get(reverse("admin:autocomplete"), query)
    listed = world.allowed.get(reverse("admin:autocomplete"), query)

    assert refused.status_code == 403
    assert listed.status_code == 200
    assert [row["id"] for row in listed.json()["results"]] == [str(world.call.pk)]


def test_the_index_of_the_admin_answers_as_today_for_a_barred_session(world):
    for name in ("admin:index", "admin:auth_group_changelist"):
        assert world.barred.get(reverse(name)).status_code == 200


def barred_request(world):
    request = RequestFactory().get("/")
    request.user = world.boss
    request.session = {BACKEND_SESSION_KEY: LOCAL}
    return request


def test_a_subclass_of_tool_admin_keeps_the_bound_and_the_user_admin_is_not_bound(
    world,
):
    class HostToolAdmin(ToolAdmin):
        def get_urls(self):
            return [
                path("host/", lambda request: None, name="host"),
                *super().get_urls(),
            ]

    tool_pages = {
        pattern.name: pattern for pattern in HostToolAdmin(Tool, admin.site).urls
    }

    assert tool_pages["host"].callback(barred_request(world)).status_code == 403
    assert (
        tool_pages["reststroke_tool_review"]
        .callback(barred_request(world), object_id="1")
        .status_code
        == 403
    )
    user_page = reverse("admin:testproject_user_change", args=[world.boss.pk])
    assert world.barred.get(user_page).status_code == 200


def test_an_include_in_the_urls_of_a_model_admin_stops_the_start():
    class IncludingToolAdmin(ToolAdmin):
        def get_urls(self):
            return [path("host/", include([])), *super().get_urls()]

    with pytest.raises(ImproperlyConfigured, match="must return path"):
        list(IncludingToolAdmin(Tool, admin.site).urls)


def _site_refuses(world, settings, monkeypatch):
    monkeypatch.setattr(admin.site, "has_permission", lambda request: False)
    return world.barred


CLIENTS = {
    "anonymous": lambda world, settings, monkeypatch: Client(),
    "non-staff": lambda world, settings, monkeypatch: signed_in_client(
        settings, person("plain"), LOCAL
    ),
    "site refuses": _site_refuses,
}


@pytest.mark.parametrize(
    ("name", "who"),
    [
        ("change", "anonymous"),
        ("change", "non-staff"),
        ("change", "site refuses"),
        ("accept", "site refuses"),
    ],
)
def test_a_person_whom_the_admin_site_does_not_let_in_goes_to_the_login(
    world, settings, monkeypatch, who, name
):
    client = CLIENTS[who](world, settings, monkeypatch)

    response = client.get(
        reverse(f"admin:reststroke_call_{name}", args=[world.call.pk])
    )

    assert response.status_code == 302
    assert response["Location"].startswith(reverse("admin:login"))


def test_the_check_of_the_host_runs_once_for_the_index_of_the_admin(world, settings):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = None
    settings.RESTSTROKE_PERSON_SIGN_IN_CHECK = COUNTING_CHECK
    client = signed_in_client(settings, world.boss, LOCAL, way="idp")
    CALLS.clear()

    response = client.get(reverse("admin:index"))

    assert "/admin/reststroke/" in response.content.decode()
    assert len(CALLS) <= 1


def test_the_check_of_the_host_runs_once_for_the_accept_page_of_a_waiting_call(
    world, settings
):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = None
    settings.RESTSTROKE_PERSON_SIGN_IN_CHECK = COUNTING_CHECK
    client = signed_in_client(settings, world.boss, LOCAL, way="idp")
    CALLS.clear()

    response = client.get(reverse("admin:reststroke_call_accept", args=[world.call.pk]))

    assert response.status_code == 200
    assert len(CALLS) == 1
