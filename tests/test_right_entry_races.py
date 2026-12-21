import pytest
from django.contrib.auth.models import Group
from django.db import transaction
from django.test import Client
from django.urls import reverse
from race_threads import a_connection_waits_for_a_lock, start_threads

from reststroke.models import DecisionRight, DecisionRightEntry, Tool

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def right():
    tool = Tool.objects.create(server="docs", name="search")
    return DecisionRight.objects.create(
        tool=tool, group=Group.objects.create(name="first")
    )


def logged_in(admin_user):
    client = Client()
    client.force_login(admin_user)
    return client


def with_level(client, right, level):
    url = reverse("admin:reststroke_decisionright_change", args=[right.pk])
    return lambda: client.post(
        url, {"tool": right.tool_id, "group": right.group_id, "level": level}
    )


def removed_and_granted():
    return [
        (e.granted, e.group_name) for e in DecisionRightEntry.objects.order_by("pk")
    ]


@pytest.mark.parametrize(
    "second_target",
    [
        pytest.param("third", id="another_group"),
        pytest.param("first", id="the_pair_that_the_page_loaded"),
    ],
)
def test_two_moves_of_one_right_at_the_same_time_remove_the_pair_that_the_other_granted(
    admin_user, right, second_target
):
    second = Group.objects.create(name="second")
    third = Group.objects.create(name="third")
    targets = {"first": right.group, "third": third}
    url = reverse("admin:reststroke_decisionright_change", args=[right.pk])

    first_client = logged_in(admin_user)
    second_client = logged_in(admin_user)

    def move_to(client, group):
        return lambda: client.post(
            url, {"tool": right.tool_id, "group": group.pk, "level": 0}
        )

    with transaction.atomic():
        DecisionRight.objects.select_for_update().get(pk=right.pk)
        first_move = start_threads(move_to(first_client, second), timeout=30)
        assert a_connection_waits_for_a_lock(connections_waiting=1)
        second_move = start_threads(
            move_to(second_client, targets[second_target]), timeout=30
        )
        assert a_connection_waits_for_a_lock(connections_waiting=2)
    first_move.join()
    second_move.join()

    assert DecisionRight.objects.get().group.name == second_target
    assert removed_and_granted() == [
        (False, "first"),
        (True, "second"),
        (False, "second"),
        (True, second_target),
    ]


def test_a_delete_page_and_a_delete_selected_of_one_right_write_one_removed_record(
    admin_user, right
):
    page = logged_in(admin_user)
    selected = logged_in(admin_user)

    def delete_on_the_page():
        url = reverse("admin:reststroke_decisionright_delete", args=[right.pk])
        return page.post(url, {"post": "yes"})

    def delete_selected():
        return selected.post(
            reverse("admin:reststroke_decisionright_changelist"),
            {
                "action": "delete_selected",
                "_selected_action": [right.pk],
                "post": "yes",
            },
        )

    with transaction.atomic():
        DecisionRight.objects.select_for_update().get(pk=right.pk)
        workers = start_threads(delete_on_the_page, delete_selected, timeout=30)
        assert a_connection_waits_for_a_lock(connections_waiting=2)
    workers.join()

    assert not DecisionRight.objects.exists()
    assert removed_and_granted() == [(False, "first")]


def test_a_delete_after_a_move_records_the_pair_that_the_delete_removed(
    admin_user, right
):
    second = Group.objects.create(name="second")
    page = logged_in(admin_user)
    url = reverse("admin:reststroke_decisionright_delete", args=[right.pk])

    with transaction.atomic():
        DecisionRight.objects.select_for_update().get(pk=right.pk)
        workers = start_threads(lambda: page.post(url, {"post": "yes"}), timeout=30)
        assert a_connection_waits_for_a_lock()
        DecisionRight.objects.filter(pk=right.pk).update(group=second)
    workers.join()

    assert not DecisionRight.objects.exists()
    assert removed_and_granted() == [(False, "second")]


def test_two_changes_of_the_level_at_the_same_time_each_name_the_level_they_replaced(
    admin_user, right
):
    DecisionRight.objects.filter(pk=right.pk).update(level=2)
    first_client = logged_in(admin_user)
    second_client = logged_in(admin_user)
    with transaction.atomic():
        DecisionRight.objects.select_for_update().get(pk=right.pk)
        first = start_threads(with_level(first_client, right, 3), timeout=30)
        assert a_connection_waits_for_a_lock(connections_waiting=1)
        second = start_threads(with_level(second_client, right, 4), timeout=30)
        assert a_connection_waits_for_a_lock(connections_waiting=2)
    first.join()
    second.join()

    assert DecisionRight.objects.get().level == 4
    assert [
        (e.granted, e.level) for e in DecisionRightEntry.objects.order_by("pk")
    ] == [
        (False, 2),
        (True, 3),
        (False, 3),
        (True, 4),
    ]


def test_a_delete_after_a_change_of_the_level_records_the_level_that_it_removed(
    admin_user, right
):
    page = logged_in(admin_user)
    url = reverse("admin:reststroke_decisionright_delete", args=[right.pk])

    with transaction.atomic():
        DecisionRight.objects.select_for_update().get(pk=right.pk)
        workers = start_threads(lambda: page.post(url, {"post": "yes"}), timeout=30)
        assert a_connection_waits_for_a_lock()
        DecisionRight.objects.filter(pk=right.pk).update(level=5)
    workers.join()

    assert not DecisionRight.objects.exists()
    assert [e.level for e in DecisionRightEntry.objects.all()] == [5]
