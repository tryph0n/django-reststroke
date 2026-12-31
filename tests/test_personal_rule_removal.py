import re
from datetime import date

import pytest
from arrival_requests import arrival_answer
from django.urls import reverse
from django.utils import translation
from requesters import make_known, make_requester
from rules import activate, propose, rule_form, rule_in_force, rule_text
from tools import client_of, search_tool, staff, superuser

from reststroke.models import (
    Call,
    Rule,
    RuleActivation,
    RuleVersion,
    Tool,
    WaitingRuleText,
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


REMOVAL_PERMISSIONS = ("change_rule", "delete_rule", "view_rule")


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
    state = "Active" if in_force else "Waits for activation"
    assert re.search(rf"<code>docs/search</code></th>\s*<td[^>]*>{state}</td>", page)
    assert "Remove this rule" in page

    response = client.post(remove_url(rule))

    assert response.status_code == 302
    assert not Rule.objects.exists()
    assert arrive(gate)["answer"] == "pending"


@pytest.mark.parametrize(
    ("text", "state"),
    [
        pytest.param({"end_date": date(2000, 1, 1)}, "Ended", id="end date past"),
        pytest.param(
            {"start_date": date(2999, 1, 1)}, "Not yet in force", id="start to come"
        ),
        pytest.param({"mode": Rule.Mode.OBSERVATION}, "On trial", id="observation"),
        pytest.param(
            {"mode": Rule.Mode.OBSERVATION, "end_date": date(2000, 1, 1)},
            "Ended",
            id="observation outside its dates",
        ),
    ],
)
def test_the_list_shows_if_a_rule_in_force_decides_calls_today(
    requester, tool, text, state
):
    rule = make_personal_rule(requester, tool)
    propose(rule, requester, **text)
    activate(rule, superuser("second"))

    with translation.override("en"):
        page = client_of(requester).get(reverse("reststroke_inbox:rules"))

    assert re.search(
        rf"<code>docs/search</code></th>\s*<td[^>]*>{state}</td>",
        page.content.decode(),
    )


def test_the_list_says_what_the_tool_does_and_shows_a_hidden_character(requester, tool):
    Tool.objects.filter(pk=tool.pk).update(what_it_does="Searches\u202e the docs.")
    make_personal_rule(requester, tool)

    page = client_of(requester).get(reverse("reststroke_inbox:rules"))

    assert (
        'Searches<span class="reststroke-escape">\\u202e</span> the docs.'
        in page.content.decode()
    )


def test_a_person_with_no_rule_sees_the_empty_list_and_no_button(requester):
    with translation.override("en"):
        page = (
            client_of(requester).get(reverse("reststroke_inbox:rules")).content.decode()
        )

    assert "You have no personal rule." in page
    assert "Remove this rule" not in page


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


@pytest.mark.parametrize(
    ("actor", "status", "removed"),
    [
        ("person", 302, True),
        ("writer", 302, True),
        ("superuser", 302, True),
        ("writer_elsewhere", 403, False),
        ("stranger", 403, False),
    ],
)
def test_who_removes_a_personal_rule_in_the_admin(
    requester, tool, actor, status, removed
):
    other_tool = Tool.objects.create(server="web", name="fetch", sends_data_out=False)
    users = {
        "person": staff("person", REMOVAL_PERMISSIONS),
        "writer": staff("writer", REMOVAL_PERMISSIONS, right_on=tool),
        "superuser": superuser("root"),
        "writer_elsewhere": staff(
            "elsewhere", REMOVAL_PERMISSIONS, right_on=other_tool
        ),
        "stranger": staff("stranger", REMOVAL_PERMISSIONS),
    }
    covered = users["person"] if actor == "person" else requester
    rule = make_personal_rule(covered, tool)

    assert admin_delete(users[actor], rule) == status
    assert Rule.objects.filter(pk=rule.pk).exists() is not removed


def test_only_a_superuser_removes_a_personal_rule_that_a_writer_made_refuse(
    requester, tool
):
    rule = make_personal_rule(requester, tool)
    activate(rule, superuser("second"))
    rule.in_force = RuleVersion.objects.create(
        rule=str(rule.pk), number=2, effect="refuse"
    )
    rule.save()
    writer = staff("writer", REMOVAL_PERMISSIONS, right_on=tool)

    assert admin_delete(writer, rule) == 403
    assert not remove_personal_rule(rule.pk, requester)
    assert Rule.objects.filter(pk=rule.pk).exists()
    assert admin_delete(superuser("root"), rule) == 302


def test_the_admin_shows_the_person_of_the_rule_with_hidden_characters_visible(tool):
    covered = make_requester(tool, "re\u202equester")
    rule = make_personal_rule(covered, tool)
    root = superuser("root")

    change = client_of(root).get(
        reverse("admin:reststroke_rule_change", args=[rule.pk])
    )
    listing = client_of(root).get(reverse("admin:reststroke_rule_changelist"))

    cell = '<td class="field-covered_person">re\\u202equester</td>'
    assert cell in listing.content.decode()
    page = change.content.decode()
    shown = '<div class="readonly">re\\u202equester</div>'
    assert re.search(rf"field-covered_person.*?{re.escape(shown)}", page, re.DOTALL)
    assert re.search(rf"field-waiting_author.*?{re.escape(shown)}", page, re.DOTALL)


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


def test_the_admin_form_refuses_to_turn_a_personal_rule_into_a_refusal(requester, tool):
    rule = make_personal_rule(requester, tool)
    writer = staff("writer", REMOVAL_PERMISSIONS, right_on=tool)
    url = reverse("admin:reststroke_rule_change", args=[rule.pk])

    response = client_of(writer).post(url, rule_form(effect="refuse"))

    assert response.status_code == 200
    assert "waiting_effect" in response.context["adminform"].form.errors
    rule.waiting.refresh_from_db()
    assert rule.waiting.effect == "accept"


def test_the_activation_page_names_the_person_of_a_personal_rule_and_no_one_for_another(
    tool,
):
    covered = make_requester(tool, "re\u202equester")
    personal = make_personal_rule(covered, tool)
    for_everyone = Rule.objects.create(tool=tool)
    WaitingRuleText.objects.create(
        rule=for_everyone, author=covered, **rule_text(Rule.Effect.ACCEPT)
    )
    root = superuser("root")

    def page(rule):
        url = reverse("admin:reststroke_rule_activate", args=[rule.pk])
        with translation.override("en"):
            return client_of(root).get(url).content.decode()

    assert (
        "This rule decides only the calls of re\\u202equester to the tool search "
        "of the server docs."
    ) in page(personal)
    everyone = page(for_everyone)
    assert (
        "This rule decides the calls to the tool search of the server docs." in everyone
    )
    assert "decides only the calls" not in everyone
