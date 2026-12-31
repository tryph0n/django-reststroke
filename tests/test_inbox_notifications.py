"""The inbox page of the notification choices: who sees and sets which one."""

import re

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse
from tools import client_of, person, superuser

from reststroke.models import NotificationChoice, TeamManager
from reststroke.pages.inbox import ROWS_PER_PAGE
from reststroke.pages.notification_reasons import GROUPS
from reststroke.signals import persons_wanting, refusal_codes, refused_event

pytestmark = pytest.mark.django_db

BIDI = chr(0x202E)
OWN = reverse("reststroke_inbox:notifications")


def of(who):
    return reverse("reststroke_inbox:person_notifications", args=[who.pk])


def team_of(manager_name, *member_names):
    team = Group.objects.create(name=f"team-{manager_name}")
    manager = person(manager_name, groups=[team])
    TeamManager.objects.create(person=manager, group=team)
    return manager, [person(name, groups=[team]) for name in member_names]


def listed(response):
    return [other.name for other in response.context["persons"]]


def test_a_person_who_is_not_staff_opens_the_page_from_its_tab_and_saves_a_choice():
    ann = person("ann")
    client = client_of(ann)

    page = client.get(OWN)
    saved = client.post(OWN, {"call_waiting": "on"})

    assert 'aria-current="page"' in page.content.decode()
    assert [tab.label for tab in page.context["tabs"] if tab.current] == [
        "Notifications"
    ]
    form = page.context["form"]
    assert form["call_waiting"].value() is True
    assert form["call_deadline_near"].value() is True
    assert form["refused_deadline_passed"].value() is True
    assert form["refused_refused_by_person"].value() is False
    assert saved.status_code == 302
    assert saved.url == OWN
    assert persons_wanting([ann], "call_waiting") == [ann]
    assert persons_wanting([ann], "call_deadline_near") == []


def test_a_person_with_no_other_person_sees_no_list_and_a_foreign_id_is_not_found():
    ann = person("ann")
    stranger = person("stranger")
    client = client_of(ann)

    page = client.get(OWN)
    foreign = client.get(of(stranger))

    assert page.context["persons"] == []
    assert "The persons of your teams" not in page.content.decode()
    assert foreign.status_code == 404
    assert client.get(of(ann)).status_code == 200


def test_a_manager_sees_the_members_only_and_changes_the_choice_of_a_member():
    manager, (member, other_member) = team_of("manager", "member", "other_member")
    stranger = person("stranger")
    client = client_of(manager)

    page = client.get(OWN)
    saved = client.post(of(member), {"every_event": "on"})
    reopened = client.get(of(member))

    assert listed(page) == ["member", "other_member"]
    assert saved.status_code == 302
    assert saved.url == of(member)
    assert NotificationChoice.objects.get(person=member).every_event is True
    assert reopened.context["form"]["every_event"].value() is True
    assert not NotificationChoice.objects.filter(
        person__in=[manager, other_member, stranger]
    ).exists()


def test_a_superuser_changes_the_choice_of_any_person():
    stranger = person("stranger")

    client_of(superuser("root")).post(of(stranger), {"call_waiting": "on"})

    assert NotificationChoice.objects.get(person=stranger).events == ["call_waiting"]


def test_a_person_outside_the_rule_is_not_found_on_a_get_and_a_post_also_a_removed_member():
    manager, (member,) = team_of("manager", "member")
    stranger = person("stranger")
    NotificationChoice.objects.create(person=stranger, events=["call_waiting"])
    NotificationChoice.objects.create(person=member, events=["call_waiting"])
    client = client_of(manager)
    assert client.get(of(member)).status_code == 200

    member.groups.clear()
    responses = [
        client.get(of(stranger)),
        client.post(of(stranger), {"every_event": "on"}),
        client.get(of(member)),
        client.post(of(member), {"every_event": "on"}),
        client.get(reverse("reststroke_inbox:person_notifications", args=[0])),
    ]

    assert [r.status_code for r in responses] == [404] * 5
    assert list(
        NotificationChoice.objects.order_by("pk").values_list("every_event", "events")
    ) == [(False, ["call_waiting"]), (False, ["call_waiting"])]


def test_a_name_with_a_hidden_character_shows_as_a_visible_escape_and_the_list_is_paged():
    root = superuser("root")
    person("an" + BIDI + "e")
    for number in range(ROWS_PER_PAGE):
        person(f"user{number:03}")
    client = client_of(root)

    first = client.get(OWN)
    second = client.get(OWN, {"page": 2})

    names = listed(first) + listed(second)
    assert len(listed(first)) == ROWS_PER_PAGE
    assert len(listed(second)) == 1
    assert "an\\u202ee" in names
    assert BIDI not in first.content.decode() + second.content.decode()
    heading = client.get(of(person("x\u0007y"))).content.decode()
    assert "x\\u0007y" in heading
    assert "\u0007" not in heading


def boxes_of(page):
    return re.findall(r'<input type="checkbox" name="(\w+)"', page)


def test_each_reason_is_on_the_page_once_with_its_group_box_and_the_other_boxes():
    page = client_of(person("ann")).get(OWN).content.decode()

    boxes = boxes_of(page)
    assert sorted(boxes) == sorted(
        ["every_event", "call_waiting", "call_deadline_near"]
        + ["refused_" + code for code in refusal_codes()]
        + [group.field for group in GROUPS]
    )
    assert page.count("<details") == len(GROUPS)


def test_the_page_opens_a_group_and_ticks_the_reason_chosen_inside_it():
    ann = person("ann")
    NotificationChoice.objects.create(
        person=ann, events=[refused_event(GROUPS[1].codes[0])]
    )

    page = client_of(ann).get(OWN).content.decode()

    assert page.count("<details open") == 1
    assert re.search(rf'name="refused_{GROUPS[1].codes[0]}"[^>]*checked', page)


def test_a_person_who_chooses_for_another_person_sees_the_same_groups_and_their_name(
    settings,
):
    settings.LANGUAGE_CODE = "en"
    manager, (member,) = team_of("manager", "member")
    client = client_of(manager)

    own = client.get(OWN).content.decode()
    other = client.get(of(member)).content.decode()

    assert boxes_of(other) == boxes_of(own)
    assert "When member gets a message" in other
    assert "A call waits for their decision" in other
    assert "A call waits for your decision" in own
    assert reverse("reststroke_inbox:notifications") in other


@pytest.mark.parametrize(
    ("language", "title"),
    [
        ("en", "When do you want a message?"),
        ("fr", "Quand voulez-vous un message\xa0?"),
    ],
)
def test_the_page_asks_its_question_in_both_languages(settings, language, title):
    settings.LANGUAGE_CODE = language

    page = client_of(person("ann")).get(OWN).content.decode()

    assert f">{title}</h1>" in page
