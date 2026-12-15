import pytest
from django.db import transaction
from django.urls import reverse
from race_threads import a_connection_waits_for_a_lock, start_threads
from requesters import make_requester
from tools import client_of, search_tool, superuser

from reststroke.models import Rule, RuleRemoval
from reststroke.rules.personal import make_personal_rule

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize("second_path", ["admin_page", "my_rules", "code"])
def test_two_removals_of_one_rule_at_the_same_time_write_one_record(second_path):
    tool = search_tool()
    covered = make_requester(tool)
    rule = make_personal_rule(covered, tool)
    admin = client_of(superuser("root"))
    delete_url = reverse("admin:reststroke_rule_delete", args=[rule.pk])
    remove_url = reverse("reststroke_inbox:remove_rule", args=[rule.pk])
    stale = Rule.objects.get(pk=rule.pk)
    second = {
        "admin_page": lambda: client_of(superuser("other")).post(
            delete_url, {"post": "yes"}
        ),
        "my_rules": lambda: client_of(covered).post(remove_url),
        "code": stale.delete,
    }[second_path]

    with transaction.atomic():
        Rule.objects.select_for_update().get(pk=rule.pk)
        workers = start_threads(
            lambda: admin.post(delete_url, {"post": "yes"}), second, timeout=30
        )
        assert a_connection_waits_for_a_lock(connections_waiting=2)
    first_outcome, second_outcome = workers.join()

    assert not Rule.objects.exists()
    assert [(r.rule, r.person_id) for r in RuleRemoval.objects.all()] == [
        (str(rule.pk), covered.pk)
    ]
    assert first_outcome.status_code == 302
    if second_path != "code":
        assert second_outcome.status_code in (302, 404)
