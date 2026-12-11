"""The records of the persons added to or removed from a group (#472)."""

import pytest
from django.contrib.auth.models import Group
from django.db import DatabaseError
from django.db.models import ProtectedError
from django.urls import reverse
from tools import person

from reststroke.models import AppendOnlyError, GroupMembershipEntry

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def alice():
    return person("alice")


@pytest.fixture
def deciders():
    return Group.objects.create(name="deciders")


@pytest.fixture
def auditors():
    return Group.objects.create(name="auditors")


def entries():
    return [
        (e.person.username, e.group_name, e.added, e.actor_id)
        for e in GroupMembershipEntry.objects.select_related("person")
    ]


def save_user_page(client, user, groups):
    response = client.post(
        reverse("admin:accounts_user_change", args=[user.pk]),
        {
            "username": user.username,
            "is_active": "on",
            "date_joined_0": "2026-01-01",
            "date_joined_1": "00:00:00",
            "groups": [group.pk for group in groups],
        },
    )
    assert response.status_code == 302


def test_the_user_page_writes_the_changes_of_groups_with_the_person_who_saved(
    admin_client, admin_user, alice, deciders, auditors
):
    save_user_page(admin_client, alice, [deciders])
    save_user_page(admin_client, alice, [auditors])
    save_user_page(admin_client, alice, [auditors])

    assert entries() == [
        ("alice", "deciders", True, admin_user.pk),
        ("alice", "deciders", False, admin_user.pk),
        ("alice", "auditors", True, admin_user.pk),
    ]


def test_each_call_of_code_writes_one_record_for_each_real_change_with_no_person(
    alice, deciders, auditors
):
    bob = person("bob")

    alice.groups.add(deciders, auditors)
    deciders.user_set.add(bob)
    alice.groups.add(deciders)
    deciders.user_set.remove(alice, bob)
    deciders.user_set.remove(alice)
    alice.groups.set([deciders])

    assert entries() == [
        ("alice", "deciders", True, None),
        ("alice", "auditors", True, None),
        ("bob", "deciders", True, None),
        ("alice", "deciders", False, None),
        ("bob", "deciders", False, None),
        ("alice", "auditors", False, None),
        ("alice", "deciders", True, None),
    ]


def test_clear_writes_a_removal_for_each_group_and_for_each_member(
    alice, deciders, auditors
):
    bob = person("bob")
    alice.groups.add(deciders, auditors)
    deciders.user_set.add(bob)
    earlier = len(entries())

    alice.groups.clear()
    alice.groups.clear()
    deciders.user_set.clear()

    assert entries()[earlier:] == [
        ("alice", "deciders", False, None),
        ("alice", "auditors", False, None),
        ("bob", "deciders", False, None),
    ]


def test_an_error_while_writing_a_record_leaves_the_groups_of_the_person(
    alice, deciders, auditors, monkeypatch
):
    alice.groups.add(deciders)
    written = GroupMembershipEntry.objects.count()

    def fail(*args, **kwargs):
        raise DatabaseError("record refused")

    monkeypatch.setattr(GroupMembershipEntry.objects, "bulk_create", fail)
    with pytest.raises(DatabaseError):
        alice.groups.add(auditors)
    with pytest.raises(DatabaseError):
        alice.groups.remove(deciders)

    assert list(alice.groups.all()) == [deciders]
    assert GroupMembershipEntry.objects.count() == written


def test_deleting_a_group_writes_no_record_and_the_earlier_ones_keep_its_name(
    alice, deciders
):
    alice.groups.add(deciders)

    deciders.delete()

    [entry] = GroupMembershipEntry.objects.all()
    assert (entry.group, entry.group_name, entry.added) == (None, "deciders", True)


def test_a_person_with_a_record_cannot_be_deleted(alice, deciders):
    alice.groups.add(deciders)

    with pytest.raises(ProtectedError):
        alice.delete()


def test_a_record_cannot_be_changed(alice, deciders):
    alice.groups.add(deciders)
    entry = GroupMembershipEntry.objects.get()

    entry.added = False
    with pytest.raises(AppendOnlyError):
        entry.save()
