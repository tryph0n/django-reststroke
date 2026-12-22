import re

import pytest
from arrival_requests import arrived_call
from django.urls import reverse
from requesters import make_known
from rules import rule_in_force, rule_text
from tools import search_tool, staff

from reststroke.models import AuditEntry, Decision, Rule, RuleVersion

pytestmark = pytest.mark.django_db


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def cited_call(tool):
    make_known(tool, call_right=False)
    call = arrived_call("pending")
    rule = rule_in_force(tool, Rule.Effect.ASK)
    AuditEntry.objects.create(
        call=call,
        old_status="",
        new_status="pending",
        rule=str(rule.pk),
        rule_version=1,
    )
    Decision.objects.create(
        call=call, outcome=Decision.Outcome.ACCEPTED, rule=str(rule.pk), rule_version=1
    )
    return call, RuleVersion.objects.get(rule=str(rule.pk), number=1)


def test_a_person_who_may_read_rule_versions_opens_the_cited_version_from_the_call(
    client, cited_call
):
    call, version = cited_call
    client.force_login(
        staff("reader", ("view_call", "view_auditentry", "view_ruleversion"))
    )
    content = client.get(
        reverse("admin:reststroke_call_change", args=[call.pk])
    ).content.decode()
    url = reverse("admin:reststroke_ruleversion_change", args=[version.pk])
    assert len(re.findall(rf'<a href="{url}">1</a>', content)) == 2
    assert client.get(url).status_code == 200


def test_a_person_who_may_not_read_rule_versions_sees_the_number_and_no_link(
    client, cited_call
):
    call, _ = cited_call
    client.force_login(staff("viewer", ("view_call", "view_auditentry")))
    content = client.get(
        reverse("admin:reststroke_call_change", args=[call.pk])
    ).content.decode()
    assert "/ruleversion/" not in content


def test_a_purged_version_shows_its_number_with_no_link(admin_client, cited_call):
    call, version = cited_call
    Rule.objects.filter(pk=version.rule).delete()
    RuleVersion._base_manager.filter(pk=version.pk).delete()
    content = admin_client.get(
        reverse("admin:reststroke_call_change", args=[call.pk])
    ).content.decode()
    assert f"/ruleversion/{version.pk}/" not in content
    cells = re.findall(r'class="field-cited_version[^"]*">\s*<p>([^<]*)</p>', content)
    assert cells.count("1") == 2


def test_the_list_of_versions_shows_one_rule_only_and_sorts_rules_by_number(
    admin_client, tool
):
    for pk in (10, 2, 3):
        rule_in_force(tool, Rule.Effect.ASK, pk=pk)
    url = reverse("admin:reststroke_ruleversion_changelist")

    def rules(**query):
        return [v.rule for v in admin_client.get(url, query).context["cl"].result_list]

    assert rules() == ["2", "3", "10"]
    assert rules(o="-2") == ["10", "3", "2"]
    assert rules(o="2") == ["2", "3", "10"]
    assert rules(rule="10") == ["10"]
    choices = admin_client.get(url).context["cl"].filter_specs[0].lookup_choices
    assert choices == [("2", "2"), ("3", "3"), ("10", "10")]


def test_a_version_of_a_rule_that_is_not_a_number_sorts_after_the_numbers_and_the_list_opens(
    admin_client, tool
):
    rule_in_force(tool, Rule.Effect.ASK, pk=10)
    rule_in_force(tool, Rule.Effect.ASK, pk=2)
    RuleVersion.objects.create(rule="A", number=1, **rule_text(Rule.Effect.ASK))
    url = reverse("admin:reststroke_ruleversion_changelist")
    response = admin_client.get(url)
    assert response.status_code == 200
    assert [v.rule for v in response.context["cl"].result_list] == ["2", "10", "A"]
    choices = response.context["cl"].filter_specs[0].lookup_choices
    assert choices == [("2", "2"), ("10", "10"), ("A", "A")]
    descending = admin_client.get(url, {"o": "-2"}).context["cl"].result_list
    assert [v.rule for v in descending] == ["A", "10", "2"]
