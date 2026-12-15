"""The admin page of the notification choices (#507): who sees and sets which one."""

import pytest
from django.contrib.auth.models import Group, Permission
from django.urls import reverse
from tools import client_of, person, superuser

from reststroke.models import NotificationChoice, TeamManager
from reststroke.signals import persons_wanting, refused_event

pytestmark = pytest.mark.django_db

OTHER_REFUSAL = refused_event("refused_by_person")


def staff_person(name, groups=(), permissions=False):
    user = person(name, groups=groups, is_staff=True)
    if permissions:
        user.user_permissions.set(
            Permission.objects.filter(
                codename__endswith="notificationchoice",
                content_type__app_label="reststroke",
            )
        )
    return user


def team_of(manager_name, *member_names):
    team = Group.objects.create(name=f"team-{manager_name}")
    manager = staff_person(manager_name, groups=[team])
    TeamManager.objects.create(person=manager, group=team)
    members = [person(name, groups=[team]) for name in member_names]
    return manager, members


def add(client, who, **boxes):
    data = {"person": who.pk} | boxes
    return client.post(reverse("admin:reststroke_notificationchoice_add"), data)


def test_a_staff_person_with_no_permission_opens_the_page_from_the_index_and_sets_their_own_choice():
    ann = staff_person("ann")
    client = client_of(ann)

    index = client.get(reverse("admin:index"))
    page = client.get(reverse("admin:reststroke_notificationchoice_add"))
    saved = add(client, ann, call_waiting="on")

    assert reverse("admin:reststroke_notificationchoice_changelist") in str(
        index.content
    )
    assert f'<option value="{ann.pk}" selected>' in page.content.decode()
    assert page.context["adminform"].form["call_waiting"].value() is True
    assert page.context["adminform"].form["call_deadline_near"].value() is True
    assert page.context["adminform"].form["refused_refused_by_person"].value() is False
    assert saved.status_code == 302
    assert NotificationChoice.objects.get(person=ann).events == ["call_waiting"]
    assert persons_wanting([ann], "call_waiting") == [ann]
    assert persons_wanting([ann], "call_deadline_near") == []


def test_a_row_reopens_with_its_boxes_and_every_event_stores_no_list():
    ann = staff_person("ann")
    client = client_of(ann)
    add(client, ann, refused_refused_by_person="on")
    row = NotificationChoice.objects.get(person=ann)
    url = reverse("admin:reststroke_notificationchoice_change", args=[row.pk])

    form = client.get(url).context["adminform"].form
    assert form["refused_refused_by_person"].value() is True
    assert form["call_waiting"].value() is False

    client.post(url, {"person": ann.pk, "every_event": "on", "call_waiting": "on"})
    row.refresh_from_db()
    assert (row.every_event, row.events) == (True, [])

    client.post(url, {"person": ann.pk})
    row.refresh_from_db()
    assert (row.every_event, row.events) == (False, [])


def test_a_manager_sets_the_choice_of_a_member_with_none_and_of_one_with_a_row():
    manager, (member, other_member) = team_of("manager", "member", "other_member")
    NotificationChoice.objects.create(person=other_member, events=[])
    client = client_of(manager)

    add(client, member, call_waiting="on")
    url = reverse(
        "admin:reststroke_notificationchoice_change",
        args=[NotificationChoice.objects.get(person=other_member).pk],
    )
    client.post(url, {"person": other_member.pk, "call_deadline_near": "on"})

    assert NotificationChoice.objects.get(person=member).events == ["call_waiting"]
    assert NotificationChoice.objects.get(person=other_member).events == [
        "call_deadline_near"
    ]


def test_a_superuser_sets_the_choice_of_any_person():
    stranger = person("stranger")

    add(client_of(superuser("root")), stranger, call_waiting="on")

    assert NotificationChoice.objects.get(person=stranger).events == ["call_waiting"]


@pytest.mark.parametrize(
    "permissions", [False, True], ids=["no-permission", "all-permissions"]
)
def test_a_staff_person_cannot_list_open_add_change_or_delete_the_choice_of_another(
    permissions,
):
    reader = staff_person("reader", permissions=permissions)
    stranger = person("stranger")
    NotificationChoice.objects.create(person=stranger, events=["call_waiting"])
    mine = NotificationChoice.objects.create(person=reader, events=[])
    row = NotificationChoice.objects.get(person=stranger)
    client = client_of(reader)
    change = reverse("admin:reststroke_notificationchoice_change", args=[row.pk])

    listed = client.get(reverse("admin:reststroke_notificationchoice_changelist"))
    added = add(client, stranger, call_deadline_near="on")
    opened = client.get(change)
    changed = client.post(change, {"person": stranger.pk, "every_event": "on"})
    deleted = client.post(
        reverse("admin:reststroke_notificationchoice_delete", args=[row.pk]),
        {"post": "yes"},
    )
    bulk = client.post(
        reverse("admin:reststroke_notificationchoice_changelist"),
        {"action": "delete_selected", "_selected_action": [row.pk], "post": "yes"},
    )

    assert list(listed.context["cl"].result_list) == [mine]
    assert added.status_code == 200
    assert opened.status_code == 302
    assert changed.status_code == 302
    assert deleted.status_code == 302
    assert bulk.status_code in (200, 302)
    row.refresh_from_db()
    assert (row.every_event, row.events) == (False, ["call_waiting"])
    assert NotificationChoice.objects.count() == 2


def test_a_manager_does_not_reach_a_person_outside_the_team_and_loses_a_removed_member():
    manager, (member,) = team_of("manager", "member")
    stranger = person("stranger")
    client = client_of(manager)
    page = client.get(reverse("admin:reststroke_notificationchoice_add"))

    offered = [pk for pk, _ in page.context["adminform"].form.fields["person"].choices]
    assert set(offered) == {"", manager.pk, member.pk}

    member.groups.clear()
    refused = add(client, member, call_waiting="on")
    assert refused.status_code == 200
    assert not NotificationChoice.objects.filter(person__in=[member, stranger]).exists()
