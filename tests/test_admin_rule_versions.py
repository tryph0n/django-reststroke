import re

import pytest
from arrival_requests import arrived_call
from django.urls import reverse
from requesters import make_known
from rules import rule_in_force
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
    assert len(re.findall(r"<p>1</p>", content)) == 2


def test_the_list_of_versions_shows_one_rule_only_and_sorts_rules_by_number(
    admin_client, tool
):
    for pk in (10, 2, 3):
        rule_in_force(tool, Rule.Effect.ASK, pk=pk)
    url = reverse("admin:reststroke_ruleversion_changelist")

    everything = admin_client.get(url).context["cl"].result_list
    assert [version.rule for version in everything] == ["2", "3", "10"]
    one = admin_client.get(url, {"rule": "10"}).context["cl"].result_list
    assert [version.rule for version in one] == ["10"]
    choices = admin_client.get(url).context["cl"].filter_specs[0].lookup_choices
    assert choices == [("2", "2"), ("3", "3"), ("10", "10")]
