import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import Client
from django.urls import reverse

from reststroke.admin import RuleAdmin
from reststroke.models import Agent, Call, Rule, RuleRight, Tool

pytestmark = pytest.mark.django_db

BODY = {
    "agent": "assistant",
    "requester": "requester",
    "server": "docs",
    "tool": "search",
    "arguments": {"query": "été"},
    "session_reference": "session-1",
    "origin_reference": "origin-1",
}
ACCEPT = Rule.Effect.ACCEPT
REFUSE = Rule.Effect.REFUSE
ASK = Rule.Effect.ASK


@pytest.fixture
def gate():
    return Client(enforce_csrf_checks=True)


@pytest.fixture
def tool():
    return Tool.objects.create(server="docs", name="search", sends_data_out=False)


@pytest.fixture
def known(tool):
    Agent.objects.create(name="assistant")
    get_user_model().objects.create_user("requester")


def make_staff(name, tool=None):
    user = get_user_model().objects.create_user(name, is_staff=True)
    user.user_permissions.set(
        Permission.objects.filter(
            codename__in=["add_rule", "change_rule", "delete_rule", "view_rule"],
            content_type__app_label="reststroke",
        )
    )
    if tool is not None:
        group = Group.objects.create(name=f"{name}-group")
        RuleRight.objects.create(tool=tool, group=group)
        user.groups.add(group)
    return user


@pytest.fixture
def writer(tool):
    return make_staff("writer", tool)


@pytest.fixture
def second_writer(tool):
    return make_staff("second-writer", tool)


def admin_url(action, *args):
    return reverse(f"admin:reststroke_rule_{action}", args=args)


def rule_data(tool, effect="accept", argument="", value="", daily_budget=""):
    return {
        "tool": tool.pk,
        "proposed_effect": effect,
        "proposed_argument": argument,
        "proposed_value": value,
        "proposed_daily_budget": daily_budget,
    }


def login(user):
    client = Client()
    client.force_login(user)
    return client


def arrive(gate, **changes):
    response = gate.post(
        reverse("reststroke:arrival"),
        {**BODY, **changes},
        content_type="application/json",
    )
    assert response.status_code == 201
    return response.json()["answer"]


def in_force(rule):
    rule.refresh_from_db()
    return (rule.effect, rule.argument, rule.value, rule.daily_budget)


def test_a_rule_added_in_the_admin_has_no_effect_on_calls(gate, known, tool, writer):
    data = {
        **rule_data(tool, "accept"),
        "effect": "refuse",
        "argument": "query",
        "value": "été",
        "daily_budget": "3",
    }
    response = login(writer).post(admin_url("add"), data)
    assert response.status_code == 302
    rule = Rule.objects.get()
    assert in_force(rule) == ("", "", "", None)
    assert rule.proposed_effect == ACCEPT
    assert rule.proposed_by == writer
    assert arrive(gate) == "pending"
    assert Call.objects.get().audit_entries.get().rule == ""


def test_a_change_in_the_admin_keeps_the_text_in_force(gate, known, tool, writer):
    rule = Rule.objects.create(tool=tool, effect=REFUSE, proposed_effect=REFUSE)
    response = login(writer).post(
        admin_url("change", rule.pk), rule_data(tool, "accept")
    )
    assert response.status_code == 302
    rule.refresh_from_db()
    assert rule.effect == REFUSE
    assert rule.proposed_effect == ACCEPT
    assert rule.proposed_by == writer
    assert arrive(gate) == "no"


def test_saving_a_change_never_writes_the_text_in_force(
    client, tool, writer, monkeypatch
):
    rule = Rule.objects.create(tool=tool, effect=REFUSE, proposed_effect=REFUSE)
    original = RuleAdmin.get_object

    def read_then_activate(self, request, object_id, from_field=None):
        found = original(self, request, object_id, from_field)
        Rule.objects.filter(pk=rule.pk).update(effect=ASK, argument="", value="")
        return found

    monkeypatch.setattr(RuleAdmin, "get_object", read_then_activate)
    client.force_login(writer)
    response = client.post(admin_url("change", rule.pk), rule_data(tool, "accept"))
    assert response.status_code == 302
    assert in_force(rule) == (ASK, "", "", None)
    assert rule.proposed_effect == ACCEPT


def test_the_author_is_the_last_person_who_changed_the_text(
    tool, writer, second_writer
):
    login(writer).post(admin_url("add"), rule_data(tool, "accept"))
    rule = Rule.objects.get()
    assert rule.proposed_by == writer
    login(second_writer).post(admin_url("change", rule.pk), rule_data(tool, "refuse"))
    rule.refresh_from_db()
    assert rule.proposed_by == second_writer
    assert rule.proposed_effect == REFUSE


def test_a_save_with_no_change_keeps_the_author(tool, writer, second_writer):
    login(writer).post(admin_url("add"), rule_data(tool, "accept"))
    rule = Rule.objects.get()
    response = login(second_writer).post(
        admin_url("change", rule.pk), rule_data(tool, "accept")
    )
    assert response.status_code == 302
    rule.refresh_from_db()
    assert rule.proposed_by == writer

    active = Rule.objects.create(tool=tool, effect=ACCEPT, proposed_effect=ACCEPT)
    response = login(second_writer).post(
        admin_url("change", active.pk), rule_data(tool, "accept")
    )
    assert response.status_code == 302
    active.refresh_from_db()
    assert active.proposed_by is None
