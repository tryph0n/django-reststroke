import pytest
from django.db import transaction
from django.urls import reverse
from race_threads import a_connection_waits_for_a_lock, start_threads
from requesters import make_requester
from rules import activate, rule_in_force, waiting_rule
from tools import RULE_PERMISSIONS, client_of, search_tool, staff, superuser

from reststroke.models import (
    Rule,
    RuleActivation,
    RuleRemoval,
    RuleVersion,
    Tool,
    WaitingRuleText,
)
from reststroke.rules import activations
from reststroke.rules.personal import make_personal_rule

pytestmark = pytest.mark.django_db(transaction=True)


def removals():
    return [
        (r.rule, r.rule_version, r.actor_id) for r in RuleRemoval.objects.order_by("pk")
    ]


@pytest.mark.parametrize(
    ("second_path", "answer"),
    [
        pytest.param("admin_page", 302, id="admin_page"),
        pytest.param("my_rules", 404, id="my_rules"),
        pytest.param("code", (0, {}), id="code"),
    ],
)
def test_a_second_removal_of_one_rule_at_the_same_time_answers_as_for_a_gone_rule(
    second_path, answer
):
    tool = search_tool()
    covered = make_requester(tool)
    rule = make_personal_rule(covered, tool)
    first_remover = superuser("root")
    delete_url = reverse("admin:reststroke_rule_delete", args=[rule.pk])
    remove_url = reverse("reststroke_inbox:remove_rule", args=[rule.pk])
    stale = Rule.objects.get(pk=rule.pk)
    second = {
        "admin_page": lambda: (
            client_of(superuser("other")).post(delete_url, {"post": "yes"}).status_code
        ),
        "my_rules": lambda: client_of(covered).post(remove_url).status_code,
        "code": stale.delete,
    }[second_path]

    with transaction.atomic():
        Rule.objects.select_for_update().get(pk=rule.pk)
        first_worker = start_threads(
            lambda: client_of(first_remover).post(delete_url, {"post": "yes"}),
            timeout=30,
        )
        assert a_connection_waits_for_a_lock(connections_waiting=1)
        second_worker = start_threads(second, timeout=30)
        assert a_connection_waits_for_a_lock(connections_waiting=2)
    [first_response] = first_worker.join()
    [second_answer] = second_worker.join()

    assert first_response.status_code == 302
    assert second_answer == answer
    assert not Rule.objects.exists()
    assert removals() == [(str(rule.pk), None, first_remover.pk)]


def delete_the_instance(rule):
    return Rule.objects.get(pk=rule.pk).delete()


def delete_by_queryset(rule):
    return Rule.objects.filter(pk=rule.pk).delete()


def delete_the_tool(rule):
    return Tool.objects.get(pk=rule.tool_id).delete()


@pytest.mark.parametrize(
    "delete",
    [
        pytest.param(delete_the_instance, id="instance"),
        pytest.param(delete_by_queryset, id="queryset"),
        pytest.param(delete_the_tool, id="tool"),
    ],
)
def test_a_delete_in_code_waiting_for_an_activation_records_the_version_it_put_in_force(
    delete,
):
    rule = rule_in_force(search_tool())

    with transaction.atomic():
        Rule.objects.select_for_update().get(pk=rule.pk)
        worker = start_threads(lambda: delete(rule), timeout=30)
        assert a_connection_waits_for_a_lock(connections_waiting=1)
        second = RuleVersion.objects.create(
            rule=str(rule.pk), number=2, effect="accept"
        )
        Rule.objects.filter(pk=rule.pk).update(in_force=second)
    worker.join()

    assert not Rule.objects.exists()
    assert removals() == [(str(rule.pk), 2, None)]


@pytest.mark.parametrize(
    "delete",
    [
        pytest.param(delete_by_queryset, id="queryset"),
        pytest.param(delete_the_tool, id="tool"),
    ],
)
def test_a_delete_in_code_at_the_same_time_as_an_activation_ends_with_no_deadlock(
    delete, monkeypatch
):
    tool = search_tool()
    activator = staff("activator", RULE_PERMISSIONS, right_on=tool)
    rule = waiting_rule(tool)
    original = activations.can_write_rules
    workers = []

    def start_the_delete_while_the_rule_is_locked(user, target):
        workers.append(start_threads(lambda: delete(rule), timeout=30))
        assert a_connection_waits_for_a_lock(connections_waiting=1)
        return original(user, target)

    monkeypatch.setattr(
        activations, "can_write_rules", start_the_delete_while_the_rule_is_locked
    )

    activation = activate(rule, activator)
    workers[0].join()

    assert isinstance(activation, RuleActivation)
    assert not Rule.objects.exists()
    assert not WaitingRuleText.objects.exists()
    assert RuleActivation.objects.get() == activation
    assert list(RuleVersion.objects.values_list("rule", "number")) == [
        (str(rule.pk), 1)
    ]
