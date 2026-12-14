import pytest
from arrival_requests import arrival_answer
from django.contrib.auth.models import Group, Permission
from django.urls import reverse
from django.utils import translation
from requesters import make_known, make_requester
from rules import activate, rule_in_force
from tools import client_of, person, search_tool, superuser

from reststroke.models import (
    Call,
    Rule,
    RuleActivation,
    RuleRight,
    RuleVersion,
    Tool,
)
from reststroke.rules.personal import make_personal_rule, remove_personal_rule

pytestmark = pytest.mark.django_db


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def requester(tool):
    return make_known(tool)


def arrive(gate, requester="requester"):
    return arrival_answer(gate, requester=requester, origin_reference=requester)


def staff(name, tool=None):
    user = person(name, is_staff=True)
    user.user_permissions.set(
        Permission.objects.filter(
            codename__in=["change_rule", "delete_rule", "view_rule"],
            content_type__app_label="reststroke",
        )
    )
    if tool is not None:
        group = Group.objects.create(name=f"{name}-group")
        RuleRight.objects.create(tool=tool, group=group)
        user.groups.add(group)
    return user


def remove_url(rule):
    return reverse("reststroke_inbox:remove_rule", args=[rule.pk])


def admin_delete(user, rule):
    url = reverse("admin:reststroke_rule_delete", args=[rule.pk])
    return client_of(user).post(url, {"post": "yes"}).status_code


@pytest.mark.parametrize("in_force", [False, True], ids=["waiting", "in force"])
def test_a_person_lists_and_removes_their_rule_and_their_next_call_waits(
    gate, requester, tool, in_force
):
    rule = make_personal_rule(requester, tool)
    if in_force:
        activate(rule, superuser("second"))
        assert arrive(gate)["answer"] == "yes"
    client = client_of(requester)
    with translation.override("en"):
        page = client.get(reverse("reststroke_inbox:rules")).content.decode()
    state = "In force" if in_force else "Waits for activation"
    assert f"<td>docs/search</td>\n      <td>{state}</td>" in page

    response = client.post(remove_url(rule))

    assert response.status_code == 302
    assert not Rule.objects.exists()
    assert arrive(gate)["answer"] == "pending"


def test_the_list_shows_only_the_rules_of_the_person(requester, tool):
    other = make_requester(tool, "other")
    make_personal_rule(other, tool)

    page = client_of(requester).get(reverse("reststroke_inbox:rules"))

    assert page.context["rows"] == []


def test_a_person_removes_no_rule_of_another_person_in_the_inbox(requester, tool):
    other = make_requester(tool, "other")
    rule = make_personal_rule(other, tool)

    response = client_of(requester).post(remove_url(rule))

    assert response.status_code == 404
    assert Rule.objects.filter(pk=rule.pk).exists()


def test_a_rule_with_no_person_is_not_removed_in_the_inbox(requester, tool):
    rule = rule_in_force(tool)

    assert client_of(requester).post(remove_url(rule)).status_code == 404
    assert not remove_personal_rule(rule.pk, superuser("root"))
    assert Rule.objects.filter(pk=rule.pk).exists()


def test_who_removes_a_personal_rule_in_the_admin(requester, tool):
    other_tool = Tool.objects.create(server="web", name="fetch", sends_data_out=False)
    actors = {
        "its person": (staff("person"), 302),
        "a writer of the tool": (staff("writer", tool), 302),
        "a superuser": (superuser("root"), 302),
        "a writer of another tool": (staff("elsewhere", other_tool), 403),
        "a person with no right": (staff("stranger"), 403),
    }
    outcome = {}
    for name, (user, _) in actors.items():
        rule = make_personal_rule(user if name == "its person" else requester, tool)
        outcome[name] = (
            admin_delete(user, rule),
            Rule.objects.filter(pk=rule.pk).exists(),
        )

    assert outcome == {
        "its person": (302, False),
        "a writer of the tool": (302, False),
        "a superuser": (302, False),
        "a writer of another tool": (403, True),
        "a person with no right": (403, True),
    }


def test_only_a_superuser_removes_a_personal_rule_that_a_writer_made_refuse(
    requester, tool
):
    rule = make_personal_rule(requester, tool)
    activate(rule, superuser("second"))
    rule.in_force = RuleVersion.objects.create(
        rule=str(rule.pk), number=2, effect="refuse"
    )
    rule.save()
    writer = staff("writer", tool)

    assert admin_delete(writer, rule) == 403
    assert not remove_personal_rule(rule.pk, requester)
    assert Rule.objects.filter(pk=rule.pk).exists()
    assert admin_delete(superuser("root"), rule) == 302


def test_the_admin_shows_the_person_of_the_rule(requester, tool):
    rule = make_personal_rule(requester, tool)
    root = superuser("root")

    change = client_of(root).get(
        reverse("admin:reststroke_rule_change", args=[rule.pk])
    )
    listing = client_of(root).get(reverse("admin:reststroke_rule_changelist"))

    assert "requester" in change.content.decode()
    assert "requester" in listing.content.decode()


def test_an_entry_that_cites_a_removed_rule_still_reads(gate, requester, tool):
    rule = make_personal_rule(requester, tool)
    activate(rule, superuser("second"))
    call = Call.objects.get(pk=arrive(gate)["call"])
    versions = list(RuleVersion.objects.values())
    activations = list(RuleActivation.objects.values())

    assert remove_personal_rule(rule.pk, requester)

    entry = call.audit_entries.get()
    assert (entry.rule, entry.rule_version) == (str(rule.pk), 1)
    assert list(RuleVersion.objects.values()) == versions != []
    assert list(RuleActivation.objects.values()) == activations != []
    page = client_of(superuser("root")).get(
        reverse("admin:reststroke_call_change", args=[call.pk])
    )
    assert page.status_code == 200
