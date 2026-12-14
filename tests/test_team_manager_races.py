import pytest
from django.contrib.auth.models import Group
from django.db import transaction
from django.test import Client
from django.urls import reverse
from race_threads import a_connection_waits_for_a_lock, start_threads
from tools import person

from reststroke.models import TeamManager, TeamManagerEntry

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def naming():
    return TeamManager.objects.create(
        person=person("boss"), group=Group.objects.create(name="first")
    )


def logged_in(admin_user):
    client = Client()
    client.force_login(admin_user)
    return client


def records():
    return [(e.named, e.group_name) for e in TeamManagerEntry.objects.order_by("pk")]


@pytest.mark.parametrize(
    "second_target",
    [
        pytest.param("third", id="another_team"),
        pytest.param("first", id="the_pair_that_the_page_loaded"),
    ],
)
def test_two_moves_of_one_naming_at_the_same_time_remove_the_pair_that_the_other_named(
    admin_user, naming, second_target
):
    second = Group.objects.create(name="second")
    third = Group.objects.create(name="third")
    targets = {"first": naming.group, "third": third}
    url = reverse("admin:reststroke_teammanager_change", args=[naming.pk])
    first_client = logged_in(admin_user)
    second_client = logged_in(admin_user)

    def move_to(client, group):
        return lambda: client.post(url, {"person": naming.person_id, "group": group.pk})

    with transaction.atomic():
        TeamManager.objects.select_for_update().get(pk=naming.pk)
        first_move = start_threads(move_to(first_client, second), timeout=30)
        assert a_connection_waits_for_a_lock(connections_waiting=1)
        second_move = start_threads(
            move_to(second_client, targets[second_target]), timeout=30
        )
        assert a_connection_waits_for_a_lock(connections_waiting=2)
    first_move.join()
    second_move.join()

    assert TeamManager.objects.get().group.name == second_target
    assert records() == [
        (True, "first"),
        (False, "first"),
        (True, "second"),
        (False, "second"),
        (True, second_target),
    ]


def test_a_delete_page_and_a_delete_selected_of_one_naming_write_one_removed_record(
    admin_user, naming
):
    page = logged_in(admin_user)
    selected = logged_in(admin_user)

    def delete_on_the_page():
        url = reverse("admin:reststroke_teammanager_delete", args=[naming.pk])
        return page.post(url, {"post": "yes"})

    def delete_selected():
        return selected.post(
            reverse("admin:reststroke_teammanager_changelist"),
            {
                "action": "delete_selected",
                "_selected_action": [naming.pk],
                "post": "yes",
            },
        )

    with transaction.atomic():
        TeamManager.objects.select_for_update().get(pk=naming.pk)
        workers = start_threads(delete_on_the_page, delete_selected, timeout=30)
        assert a_connection_waits_for_a_lock(connections_waiting=2)
    workers.join()

    assert not TeamManager.objects.exists()
    assert records() == [(True, "first"), (False, "first")]


def test_a_delete_after_a_move_records_the_pair_that_the_delete_removed(
    admin_user, naming
):
    second = Group.objects.create(name="second")
    page = logged_in(admin_user)
    url = reverse("admin:reststroke_teammanager_delete", args=[naming.pk])

    with transaction.atomic():
        TeamManager.objects.select_for_update().get(pk=naming.pk)
        workers = start_threads(lambda: page.post(url, {"post": "yes"}), timeout=30)
        assert a_connection_waits_for_a_lock()
        TeamManager.objects.filter(pk=naming.pk).update(group=second)
    workers.join()

    assert not TeamManager.objects.exists()
    assert records() == [(True, "first"), (False, "second")]


def test_a_save_that_waits_for_a_delete_of_its_naming_stores_nothing(naming):
    stale = TeamManager.objects.get(pk=naming.pk)
    stale.group = Group.objects.create(name="second")

    with transaction.atomic():
        TeamManager.objects.select_for_update().get(pk=naming.pk)
        workers = start_threads(stale.save, timeout=30)
        assert a_connection_waits_for_a_lock()
        TeamManager.objects.filter(pk=naming.pk).delete()
    workers.join()

    assert not TeamManager.objects.exists()
    assert records() == [(True, "first"), (False, "first")]
