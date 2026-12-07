from datetime import date

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils.translation import gettext
from rules import (
    check_waiting_text,
    rule_form,
    rule_in_force,
    text_in_force,
    waiting_rule,
    waiting_text,
)

from reststroke.models import Rule, RuleRight, Tool, WaitingRuleText
from reststroke.rights import can_write_rules, rule_tools


@pytest.fixture
def tool(db):
    return Tool.objects.create(server="docs", name="search", sends_data_out=False)


@pytest.fixture
def other_tool(db):
    return Tool.objects.create(server="web", name="fetch", sends_data_out=False)


def _staff(name, tool=None):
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
    return _staff("writer", tool)


@pytest.fixture
def other_writer(other_tool):
    return _staff("other_writer", other_tool)


@pytest.fixture
def stranger(db):
    return _staff("stranger")


@pytest.fixture
def rule(tool):
    return rule_in_force(tool, Rule.Effect.ACCEPT)


def _url(action, *args):
    return reverse(f"admin:reststroke_rule_{action}", args=args)


def test_a_writer_adds_a_rule_on_their_tool_in_the_admin(client, writer, tool):
    client.force_login(writer)
    response = client.post(_url("add"), rule_form(tool))
    assert response.status_code == 302
    assert waiting_text(Rule.objects.get(tool=tool))["effect"] == "accept"


def test_a_staff_user_without_the_right_cannot_add_a_rule(client, stranger, tool):
    client.force_login(stranger)
    assert client.get(_url("add")).status_code == 403
    assert client.post(_url("add"), rule_form(tool)).status_code == 403
    assert not Rule.objects.exists()


def test_the_add_form_offers_only_the_tools_with_the_right(
    client, writer, tool, other_tool
):
    client.force_login(writer)
    response = client.get(_url("add"))
    assert list(response.context["adminform"].form.fields["tool"].queryset) == [tool]


def test_without_the_right_a_rule_cannot_be_changed_or_deleted(
    client, other_writer, rule
):
    client.force_login(other_writer)
    assert (
        client.post(_url("change", rule.pk), rule_form(rule.tool, "refuse")).status_code
        == 403
    )
    assert client.get(_url("delete", rule.pk)).status_code == 403
    assert client.post(_url("delete", rule.pk), {"post": "yes"}).status_code == 403
    rule.refresh_from_db()
    assert text_in_force(rule)["effect"] == Rule.Effect.ACCEPT


def test_the_right_to_write_rules_is_not_enough_without_the_model_permission(
    client, tool, rule
):
    user = get_user_model().objects.create_user("no-permission", is_staff=True)
    group = Group.objects.create(name="no-permission-group")
    RuleRight.objects.create(tool=tool, group=group)
    user.groups.add(group)
    user.user_permissions.add(
        Permission.objects.get(
            codename="view_rule", content_type__app_label="reststroke"
        )
    )
    client.force_login(user)
    assert client.post(_url("add"), rule_form(tool)).status_code == 403
    assert (
        client.post(_url("change", rule.pk), rule_form(tool, "refuse")).status_code
        == 403
    )
    assert client.post(_url("delete", rule.pk), {"post": "yes"}).status_code == 403
    rule.refresh_from_db()
    assert text_in_force(rule)["effect"] == Rule.Effect.ACCEPT


def test_an_inactive_user_with_a_right_has_no_tool_to_write_rules_on(writer, tool):
    assert list(rule_tools(writer)) == [tool]
    writer.is_active = False
    writer.save()
    assert not rule_tools(writer).exists()


def test_the_tool_of_a_rule_cannot_change(client, rule, tool, other_tool):
    both = _staff("both", tool)
    group = Group.objects.get(name="both-group")
    RuleRight.objects.create(tool=other_tool, group=group)
    client.force_login(both)
    page = client.get(_url("change", rule.pk))
    assert "tool" not in page.context["adminform"].form.fields
    client.post(_url("change", rule.pk), rule_form(other_tool))
    rule.refresh_from_db()
    assert rule.tool == tool


def test_the_rules_have_no_bulk_action(client, writer, rule):
    client.force_login(writer)
    response = client.get(_url("changelist"))
    assert response.status_code == 200
    assert "delete_selected" not in response.content.decode()
    client.post(
        _url("changelist"),
        {"action": "delete_selected", "_selected_action": [rule.pk], "post": "yes"},
    )
    assert Rule.objects.filter(pk=rule.pk).exists()


def test_a_superuser_writes_a_rule_on_any_tool(admin_client, other_tool):
    response = admin_client.post(_url("add"), rule_form(other_tool))
    assert response.status_code == 302
    assert Rule.objects.filter(tool=other_tool).count() == 1


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        ("inactive", False),
        ("no tool", False),
        ("superuser", True),
        ("right on the tool", True),
        ("right on another tool", False),
    ],
)
def test_who_can_write_rules(db, tool, other_tool, kind, expected):
    user = get_user_model().objects.create_user("u", is_staff=True)
    target = tool
    if kind == "inactive":
        group = Group.objects.create(name="g")
        RuleRight.objects.create(tool=tool, group=group)
        user.groups.add(group)
        user.is_active = False
    elif kind == "no tool":
        user.is_superuser = True
        target = None
    elif kind == "superuser":
        user.is_superuser = True
    elif kind in ("right on the tool", "right on another tool"):
        group = Group.objects.create(name="g")
        RuleRight.objects.create(
            tool=tool if kind == "right on the tool" else other_tool, group=group
        )
        user.groups.add(group)
    assert can_write_rules(user, target) is expected


def test_a_value_needs_an_argument_name(tool):
    with pytest.raises(ValidationError):
        check_waiting_text(tool, "accept", value="x")


@pytest.mark.parametrize("page", ["add", "change"])
@pytest.mark.parametrize(
    ("text", "field", "message"),
    [
        pytest.param(
            {"value": "x"},
            "value",
            "A value needs the name of an argument.",
            id="value without argument",
        ),
        pytest.param(
            {"effect": "refuse", "daily_budget": 5},
            "daily_budget",
            'Only an "accept" rule has a daily budget.',
            id="budget on a rule that does not accept",
        ),
        pytest.param(
            {"effect": "refuse", "start_date": "2026-05-02", "end_date": "2026-05-01"},
            "end_date",
            "The end date cannot be before the start date.",
            id="end before start",
        ),
        pytest.param(
            {"effect": "accept"},
            "effect",
            'A tool marked "sends data out" cannot have an "accept" rule.',
            id="accept on a marked tool",
        ),
    ],
)
def test_each_check_of_a_waiting_text_gives_its_error_on_its_field(
    client, writer, tool, page, text, field, message
):
    tool.sends_data_out = field == "effect"
    tool.save()
    client.force_login(writer)
    if page == "add":
        url, data = _url("add"), rule_form(tool, **text)
    else:
        rule = rule_in_force(tool, Rule.Effect.REFUSE)
        url, data = _url("change", rule.pk), rule_form(**text)

    response = client.post(url, data)

    assert response.status_code == 200
    errors = response.context["adminform"].form.errors
    assert errors[f"waiting_{field}"] == [gettext(message)]
    assert not WaitingRuleText.objects.exists()


def test_a_new_tool_is_marked_sends_data_out(db):
    assert Tool.objects.create(server="mail", name="send").sends_data_out is True


def test_an_accept_rule_on_a_marked_tool_is_not_saved(tool):
    tool.sends_data_out = True
    tool.save()
    with pytest.raises(ValidationError) as error:
        check_waiting_text(tool, "accept")
    assert "effect" in error.value.error_dict


@pytest.mark.parametrize("effect", ["refuse"])
def test_a_refuse_or_ask_rule_on_a_marked_tool_is_saved(client, writer, tool, effect):
    tool.sends_data_out = True
    tool.save()
    client.force_login(writer)
    response = client.post(_url("add"), rule_form(tool, effect))
    assert response.status_code == 302
    assert [waiting_text(rule)["effect"] for rule in Rule.objects.all()] == [effect]


def test_without_the_right_the_budget_cannot_be_changed(client, other_writer, tool):
    rule = rule_in_force(tool, Rule.Effect.ACCEPT, daily_budget=20)
    client.force_login(other_writer)
    response = client.post(_url("change", rule.pk), rule_form(tool, daily_budget=1000))
    assert response.status_code == 403
    assert not WaitingRuleText.objects.exists()
    response = client.post(_url("add"), rule_form(tool, daily_budget=5))
    assert response.status_code == 200
    assert Rule.objects.count() == 1


@pytest.mark.parametrize("effect", ["refuse"])
def test_a_budget_needs_an_accept_rule(tool, effect):
    with pytest.raises(ValidationError) as error:
        check_waiting_text(tool, effect, daily_budget=5)
    assert "daily_budget" in error.value.error_dict


def test_an_end_date_before_the_start_date_is_refused(tool):
    with pytest.raises(ValidationError) as error:
        check_waiting_text(
            tool, "refuse", start_date=date(2026, 5, 2), end_date=date(2026, 5, 1)
        )
    assert list(error.value.error_dict) == ["end_date"]
    check_waiting_text(
        tool, "refuse", start_date=date(2026, 5, 1), end_date=date(2026, 5, 1)
    )


@pytest.mark.parametrize("effect", [Rule.Effect.REFUSE, Rule.Effect.ASK])
def test_only_a_superuser_deletes_an_active_refuse_or_ask_rule(
    client, admin_client, writer, tool, effect
):
    rule = rule_in_force(tool, effect)
    client.force_login(writer)
    assert client.get(_url("delete", rule.pk)).status_code == 403
    assert client.post(_url("delete", rule.pk), {"post": "yes"}).status_code == 403
    assert Rule.objects.filter(pk=rule.pk).exists()

    response = admin_client.post(_url("delete", rule.pk), {"post": "yes"})

    assert response.status_code == 302
    assert not Rule.objects.exists()


def test_a_writer_deletes_a_rule_that_never_decided_or_an_active_accept_rule(
    client, writer, tool, rule
):
    client.force_login(writer)
    waiting = waiting_rule(tool, effect=Rule.Effect.REFUSE)
    for target in (waiting, rule):
        response = client.post(_url("delete", target.pk), {"post": "yes"})
        assert response.status_code == 302
    assert not Rule.objects.exists()
