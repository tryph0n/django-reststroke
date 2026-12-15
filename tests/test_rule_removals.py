import pytest
from django.contrib.auth.models import Group, Permission
from django.db import DatabaseError, models, transaction
from django.db.models import ProtectedError
from django.urls import reverse
from requesters import make_requester
from rules import rule_in_force, waiting_rule
from tools import client_of, person, search_tool, superuser

from reststroke.models import (
    Rule,
    RuleRemoval,
    RuleRight,
    RuleVersion,
    Tool,
    WaitingRuleText,
)
from reststroke.rules.personal import make_personal_rule, remove_personal_rule

pytestmark = pytest.mark.django_db


@pytest.fixture
def tool():
    return search_tool()


def removals():
    return [
        (r.rule, r.rule_version, r.server_name, r.tool_name, r.person_id, r.actor_id)
        for r in RuleRemoval.objects.order_by("pk")
    ]


def delete_page(rule):
    return reverse("admin:reststroke_rule_delete", args=[rule.pk])


def writer(tool, name="writer"):
    user = person(name, is_staff=True)
    user.user_permissions.set(
        Permission.objects.filter(
            codename__in=["change_rule", "delete_rule", "view_rule"],
            content_type__app_label="reststroke",
        )
    )
    group = Group.objects.create(name=f"{name}-group")
    RuleRight.objects.create(tool=tool, group=group)
    user.groups.add(group)
    return user


def test_a_delete_page_removing_a_rule_in_force_writes_the_record_with_the_person(
    admin_client, admin_user, tool
):
    rule = rule_in_force(tool)

    admin_client.post(delete_page(rule), {"post": "yes"})

    assert removals() == [(str(rule.pk), 1, "docs", "search", None, admin_user.pk)]
    assert not Rule.objects.exists()


def test_a_rule_never_activated_has_an_empty_version(admin_client, admin_user, tool):
    rule = waiting_rule(tool)

    admin_client.post(delete_page(rule), {"post": "yes"})

    assert removals() == [(str(rule.pk), None, "docs", "search", None, admin_user.pk)]
    assert not WaitingRuleText.objects.exists()


def test_a_personal_rule_records_the_person_that_it_covers(
    admin_client, admin_user, tool
):
    covered = make_requester(tool)
    rule = make_personal_rule(covered, tool)

    admin_client.post(delete_page(rule), {"post": "yes"})

    assert removals() == [
        (str(rule.pk), None, "docs", "search", covered.pk, admin_user.pk)
    ]


def test_the_record_names_the_number_of_the_version_in_force(admin_client, tool):
    rule = rule_in_force(tool)
    second = RuleVersion.objects.create(rule=str(rule.pk), number=2, effect="accept")
    Rule.objects.filter(pk=rule.pk).update(in_force=second)

    admin_client.post(delete_page(rule), {"post": "yes"})

    assert [r[1] for r in removals()] == [2]


def test_a_delete_page_refused_for_an_active_refuse_rule_writes_no_record(tool):
    rule = rule_in_force(tool, effect=Rule.Effect.REFUSE)

    response = client_of(writer(tool)).post(delete_page(rule), {"post": "yes"})

    assert response.status_code == 403
    assert Rule.objects.filter(pk=rule.pk).exists()
    assert not RuleRemoval.objects.exists()


def test_a_removal_on_my_rules_records_that_person_as_the_actor(tool):
    covered = make_requester(tool)
    rule = make_personal_rule(covered, tool)

    response = client_of(covered).post(
        reverse("reststroke_inbox:remove_rule", args=[rule.pk])
    )

    assert response.status_code == 302
    assert removals() == [
        (str(rule.pk), None, "docs", "search", covered.pk, covered.pk)
    ]


def test_a_refused_removal_of_a_personal_rule_writes_no_record(tool):
    covered = make_requester(tool)
    rule = make_personal_rule(covered, tool)

    assert not remove_personal_rule(rule.pk, person("stranger"))

    assert Rule.objects.filter(pk=rule.pk).exists()
    assert not RuleRemoval.objects.exists()


def test_a_tool_deleted_in_code_records_each_of_its_rules_with_no_person_who_acted(
    tool,
):
    other = Tool.objects.create(server="docs", name="write")
    first = rule_in_force(tool)
    second = waiting_rule(tool)
    kept = rule_in_force(other)

    tool.delete()

    assert sorted(removals()) == sorted(
        [
            (str(first.pk), 1, "docs", "search", None, None),
            (str(second.pk), None, "docs", "search", None, None),
        ]
    )
    assert Rule.objects.get() == kept


class RuleProxy(Rule):
    """A host model on the table of the rules."""

    class Meta:
        proxy = True
        app_label = "reststroke"


class HiddenRules(models.Manager):
    """A default manager that returns no rule, as a host manager may filter."""

    def get_queryset(self):
        return super().get_queryset().none()


class HiddenRuleProxy(Rule):
    """A proxy whose default manager does not return the rule."""

    objects = HiddenRules()

    class Meta:
        proxy = True
        app_label = "reststroke"


def delete_one(model, rule):
    model._base_manager.get(pk=rule.pk).delete()


def delete_in_queryset(model, rule):
    model._base_manager.filter(pk=rule.pk).delete()


@pytest.mark.parametrize(
    ("model", "delete"),
    [
        pytest.param(Rule, delete_one, id="model_instance"),
        pytest.param(Rule, delete_in_queryset, id="model_queryset"),
        pytest.param(RuleProxy, delete_one, id="proxy_instance"),
        pytest.param(HiddenRuleProxy, delete_one, id="hidden_proxy_instance"),
    ],
)
def test_a_delete_in_code_writes_one_record_with_no_person_who_acted(
    tool, model, delete
):
    rule = rule_in_force(tool)

    delete(model, rule)

    assert removals() == [(str(rule.pk), 1, "docs", "search", None, None)]
    assert not Rule.objects.exists()


def test_a_second_delete_of_a_rule_that_is_gone_writes_no_second_record(tool):
    rule = rule_in_force(tool)
    stale = Rule.objects.get(pk=rule.pk)
    rule.delete()

    stale.delete()

    assert len(removals()) == 1


def on_the_admin_page(admin_client, covered, rule):
    admin_client.post(delete_page(rule), {"post": "yes"})


def on_my_rules(admin_client, covered, rule):
    client_of(covered).post(reverse("reststroke_inbox:remove_rule", args=[rule.pk]))


def in_code(admin_client, covered, rule):
    with transaction.atomic():
        rule.delete()


@pytest.mark.parametrize(
    "remove",
    [
        pytest.param(on_the_admin_page, id="admin"),
        pytest.param(on_my_rules, id="my_rules"),
        pytest.param(in_code, id="code"),
    ],
)
def test_an_error_while_writing_the_record_leaves_the_rule_and_its_waiting_text(
    admin_client, tool, monkeypatch, remove
):
    covered = make_requester(tool)
    rule = make_personal_rule(covered, tool)

    def refuse(**fields):
        raise DatabaseError("record refused")

    monkeypatch.setattr(RuleRemoval.objects, "create", refuse)

    with pytest.raises(DatabaseError):
        remove(admin_client, covered, rule)

    assert Rule.objects.get() == rule
    assert WaitingRuleText.objects.get().rule == rule
    assert not RuleRemoval.objects.exists()


@pytest.mark.parametrize("field", ["person", "actor"])
def test_a_user_that_a_record_cites_cannot_be_deleted(tool, field):
    covered = make_requester(tool)
    rule = make_personal_rule(covered, tool)
    remove_personal_rule(rule.pk, superuser("root"))
    cited = getattr(RuleRemoval.objects.get(), field)

    with pytest.raises(ProtectedError, match=rf"'RuleRemoval\.{field}'"):
        cited.delete()
