import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils.translation import gettext

from reststroke.models import Rule, RuleRight, Tool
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
    return Rule.objects.create(
        tool=tool, effect=Rule.Effect.ACCEPT, proposed_effect=Rule.Effect.ACCEPT
    )


def _url(action, *args):
    return reverse(f"admin:reststroke_rule_{action}", args=args)


def _data(tool, effect="accept", argument="", value="", daily_budget=""):
    return {
        "tool": tool.pk,
        "proposed_effect": effect,
        "proposed_argument": argument,
        "proposed_value": value,
        "proposed_daily_budget": daily_budget,
        "proposed_mode": "active",
    }


def test_a_writer_adds_a_rule_on_their_tool_in_the_admin(client, writer, tool):
    client.force_login(writer)
    response = client.post(_url("add"), _data(tool))
    assert response.status_code == 302
    assert Rule.objects.filter(tool=tool, proposed_effect="accept").count() == 1


def test_a_staff_user_without_the_right_cannot_add_a_rule(client, stranger, tool):
    client.force_login(stranger)
    assert client.get(_url("add")).status_code == 403
    assert client.post(_url("add"), _data(tool)).status_code == 403
    assert not Rule.objects.exists()


def test_the_add_form_offers_only_the_tools_with_the_right(
    client, writer, tool, other_tool
):
    client.force_login(writer)
    response = client.get(_url("add"))
    assert list(response.context["adminform"].form.fields["tool"].queryset) == [tool]


def test_a_rule_on_a_tool_without_the_right_is_not_saved(
    client, other_writer, tool, other_tool
):
    client.force_login(other_writer)
    response = client.post(_url("add"), _data(tool))
    assert response.status_code == 200
    assert not Rule.objects.exists()


def test_without_the_right_a_rule_cannot_be_changed_or_deleted(
    client, other_writer, rule
):
    client.force_login(other_writer)
    assert (
        client.post(_url("change", rule.pk), _data(rule.tool, "refuse")).status_code
        == 403
    )
    assert client.get(_url("delete", rule.pk)).status_code == 403
    assert client.post(_url("delete", rule.pk), {"post": "yes"}).status_code == 403
    rule.refresh_from_db()
    assert rule.effect == Rule.Effect.ACCEPT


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
    assert client.post(_url("add"), _data(tool)).status_code == 403
    assert (
        client.post(_url("change", rule.pk), _data(tool, "refuse")).status_code == 403
    )
    assert client.post(_url("delete", rule.pk), {"post": "yes"}).status_code == 403
    rule.refresh_from_db()
    assert rule.effect == Rule.Effect.ACCEPT


def test_an_inactive_user_with_a_right_has_no_tool_to_write_rules_on(writer, tool):
    assert list(rule_tools(writer)) == [tool]
    writer.is_active = False
    writer.save()
    assert not rule_tools(writer).exists()


def test_a_writer_changes_and_deletes_a_rule_on_their_tool(client, writer, rule):
    client.force_login(writer)
    response = client.post(_url("change", rule.pk), _data(rule.tool, "refuse"))
    assert response.status_code == 302
    rule.refresh_from_db()
    assert rule.proposed_effect == Rule.Effect.REFUSE
    assert rule.effect == Rule.Effect.ACCEPT
    response = client.post(_url("delete", rule.pk), {"post": "yes"})
    assert response.status_code == 302
    assert not Rule.objects.exists()


def test_the_tool_of_a_rule_cannot_change(client, rule, tool, other_tool):
    both = _staff("both", tool)
    group = Group.objects.get(name="both-group")
    RuleRight.objects.create(tool=other_tool, group=group)
    client.force_login(both)
    page = client.get(_url("change", rule.pk))
    assert "tool" not in page.context["adminform"].form.fields
    client.post(_url("change", rule.pk), _data(other_tool))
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
    response = admin_client.post(_url("add"), _data(other_tool))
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
        ("no group", False),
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


def test_a_value_needs_an_argument_name(client, writer, tool):
    with pytest.raises(ValidationError):
        Rule(tool=tool, proposed_effect="accept", proposed_value="x").full_clean()
    client.force_login(writer)
    response = client.post(_url("add"), _data(tool, value="x"))
    assert response.status_code == 200
    assert not Rule.objects.exists()


def test_a_superuser_gives_a_right_to_write_rules_in_the_admin(admin_client, tool):
    group = Group.objects.create(name="writers")
    url = reverse("admin:reststroke_ruleright_add")
    response = admin_client.post(url, {"tool": tool.pk, "group": group.pk})
    assert response.status_code == 302
    assert RuleRight.objects.filter(tool=tool, group=group).count() == 1


def test_a_staff_user_without_permission_cannot_give_a_right_to_write_rules(
    client, tool
):
    group = Group.objects.create(name="writers")
    staff = get_user_model().objects.create_user("staff", is_staff=True)
    client.force_login(staff)
    url = reverse("admin:reststroke_ruleright_add")
    assert client.post(url, {"tool": tool.pk, "group": group.pk}).status_code == 403
    assert not RuleRight.objects.exists()


def test_a_group_has_one_right_to_write_rules_per_tool(tool):
    group = Group.objects.create(name="writers")
    RuleRight.objects.create(tool=tool, group=group)
    with pytest.raises(IntegrityError), transaction.atomic():
        RuleRight.objects.create(tool=tool, group=group)


def test_deleting_a_tool_deletes_its_rules_and_rights_to_write_rules(tool):
    group = Group.objects.create(name="writers")
    RuleRight.objects.create(tool=tool, group=group)
    Rule.objects.create(tool=tool, effect=Rule.Effect.ASK)
    tool.delete()
    assert not Rule.objects.exists()
    assert not RuleRight.objects.exists()


def test_a_new_tool_is_marked_sends_data_out(db):
    assert Tool.objects.create(server="mail", name="send").sends_data_out is True


def test_an_accept_rule_on_a_marked_tool_is_not_saved(client, writer, tool):
    tool.sends_data_out = True
    tool.save()
    with pytest.raises(ValidationError) as error:
        Rule(tool=tool, proposed_effect="accept").full_clean()
    assert "proposed_effect" in error.value.error_dict
    client.force_login(writer)
    response = client.post(_url("add"), _data(tool))
    assert response.status_code == 200
    assert response.context["adminform"].form.errors["proposed_effect"] == [
        gettext('A tool marked "sends data out" cannot have an "accept" rule.')
    ]
    assert not Rule.objects.exists()


def test_a_rule_cannot_become_accept_on_a_marked_tool(client, writer, tool):
    tool.sends_data_out = True
    tool.save()
    rule = Rule.objects.create(
        tool=tool, effect=Rule.Effect.ASK, proposed_effect=Rule.Effect.ASK
    )
    client.force_login(writer)
    response = client.post(_url("change", rule.pk), _data(tool, "accept"))
    assert response.status_code == 200
    rule.refresh_from_db()
    assert rule.effect == Rule.Effect.ASK
    assert rule.proposed_effect == Rule.Effect.ASK


@pytest.mark.parametrize("effect", ["refuse", "ask"])
def test_a_refuse_or_ask_rule_on_a_marked_tool_is_saved(client, writer, tool, effect):
    tool.sends_data_out = True
    tool.save()
    client.force_login(writer)
    response = client.post(_url("add"), _data(tool, effect))
    assert response.status_code == 302
    assert Rule.objects.filter(tool=tool, proposed_effect=effect).count() == 1


def test_a_writer_sets_the_budget_of_a_rule_on_their_tool(client, writer, tool):
    client.force_login(writer)
    response = client.post(_url("add"), _data(tool, daily_budget=20))
    assert response.status_code == 302
    rule = Rule.objects.get(tool=tool)
    assert rule.proposed_daily_budget == 20
    response = client.post(_url("change", rule.pk), _data(tool, daily_budget=5))
    assert response.status_code == 302
    rule.refresh_from_db()
    assert rule.proposed_daily_budget == 5


def test_without_the_right_the_budget_cannot_be_changed(client, other_writer, tool):
    rule = Rule.objects.create(
        tool=tool,
        effect=Rule.Effect.ACCEPT,
        daily_budget=20,
        proposed_effect=Rule.Effect.ACCEPT,
        proposed_daily_budget=20,
    )
    client.force_login(other_writer)
    response = client.post(_url("change", rule.pk), _data(tool, daily_budget=1000))
    assert response.status_code == 403
    rule.refresh_from_db()
    assert rule.proposed_daily_budget == 20
    response = client.post(_url("add"), _data(tool, daily_budget=5))
    assert response.status_code == 200
    assert Rule.objects.count() == 1


@pytest.mark.parametrize("effect", ["refuse", "ask"])
def test_a_budget_needs_an_accept_rule(client, writer, tool, effect):
    with pytest.raises(ValidationError) as error:
        Rule(tool=tool, proposed_effect=effect, proposed_daily_budget=5).full_clean()
    assert "proposed_daily_budget" in error.value.error_dict
    client.force_login(writer)
    response = client.post(_url("add"), _data(tool, effect, daily_budget=5))
    assert response.status_code == 200
    assert response.context["adminform"].form.errors["proposed_daily_budget"] == [
        gettext('Only an "accept" rule has a daily budget.')
    ]
    assert not Rule.objects.exists()
    rule = Rule.objects.create(
        tool=tool,
        effect=Rule.Effect.ACCEPT,
        daily_budget=5,
        proposed_effect=Rule.Effect.ACCEPT,
        proposed_daily_budget=5,
    )
    response = client.post(_url("change", rule.pk), _data(tool, effect, daily_budget=5))
    assert response.status_code == 200
    rule.refresh_from_db()
    assert rule.proposed_effect == Rule.Effect.ACCEPT


def test_a_rule_has_no_budget_by_default(client, writer, tool):
    assert Rule.objects.create(tool=tool, effect="ask").daily_budget is None
    client.force_login(writer)
    response = client.post(_url("add"), _data(tool))
    assert response.status_code == 302
    assert Rule.objects.get(proposed_effect="accept").proposed_daily_budget is None


def test_a_budget_cannot_be_negative(client, writer, tool):
    client.force_login(writer)
    response = client.post(_url("add"), _data(tool, daily_budget=-1))
    assert response.status_code == 200
    assert not Rule.objects.exists()


@pytest.mark.parametrize("effect", [Rule.Effect.REFUSE, Rule.Effect.ASK])
def test_only_a_superuser_deletes_an_active_refuse_or_ask_rule(
    client, admin_client, writer, tool, effect
):
    rule = Rule.objects.create(tool=tool, effect=effect, proposed_effect=effect)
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
    waiting = Rule.objects.create(tool=tool, proposed_effect=Rule.Effect.REFUSE)
    for target in (waiting, rule):
        response = client.post(_url("delete", target.pk), {"post": "yes"})
        assert response.status_code == 302
    assert not Rule.objects.exists()
