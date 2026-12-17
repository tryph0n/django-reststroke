"""The records of the superuser and active flags of a person (#473)."""

import pytest
from django.contrib.auth import get_user_model
from django.db import DatabaseError, connection
from django.test.utils import CaptureQueriesContext
from tools import person, sign_in_filter, user_change_url

from reststroke.models import PersonStatusEntry

pytestmark = pytest.mark.django_db(transaction=True)


def entries(of=None):
    rows = PersonStatusEntry.objects.select_related("person")
    if of is not None:
        rows = rows.filter(**sign_in_filter(of, "person__"))
    return [(e.person.get_username(), e.flag, e.is_set, e.actor_id) for e in rows]


def save_user_page(client, user, **fields):
    flags = {
        name: "on"
        for name in ("is_active", "is_superuser")
        if fields.pop(name, getattr(user, name))
    }
    response = client.post(
        user_change_url(user),
        {
            user.USERNAME_FIELD: user.get_username(),
            "first_name": fields.pop("first_name", user.first_name),
            "date_joined_0": "2026-01-01",
            "date_joined_1": "00:00:00",
            **flags,
        },
    )
    assert response.status_code == 302


@pytest.mark.parametrize(
    ("saves", "expected"),
    [
        (
            [{"is_superuser": True}, {"is_superuser": False}],
            [("superuser", True), ("superuser", False)],
        ),
        (
            [{"is_active": False}, {"is_active": True}],
            [("active", False), ("active", True)],
        ),
        (
            [{"is_active": False, "is_superuser": True}],
            [("superuser", True), ("active", False)],
        ),
        ([{"first_name": "Alice"}], []),
    ],
    ids=["superuser", "active", "both_flags_in_one_save", "no_flag_changed"],
)
def test_the_user_page_writes_each_changed_flag_with_the_person_who_saved(
    admin_client, admin_user, saves, expected
):
    alice = person("alice")

    for fields in saves:
        save_user_page(admin_client, alice, **fields)
        alice.refresh_from_db()

    assert entries("alice") == [
        ("alice", flag, is_set, admin_user.pk) for flag, is_set in expected
    ]


def test_a_save_in_code_writes_a_record_with_no_person_only_for_a_change():
    alice = person("alice")
    alice.save()
    alice.is_active = False
    alice.save()
    alice.is_active = False
    alice.save()

    assert entries() == [("alice", "active", False, None)]


def test_a_save_with_update_fields_writes_only_the_fields_that_it_saves():
    alice = person("alice")
    alice.is_active = False
    alice.is_superuser = True

    alice.save(update_fields=["is_active"])

    assert entries() == [("alice", "active", False, None)]


def test_creating_a_superuser_writes_one_record_and_creating_another_person_none():
    get_user_model().objects.create_superuser("root", password="x")
    person("alice")
    person("carol", is_active=False)

    assert entries() == [("root", "superuser", True, None)]


def test_a_sign_in_save_of_last_login_writes_no_record_and_runs_only_the_update():
    alice = person("alice")

    with CaptureQueriesContext(connection) as queries:
        alice.save(update_fields=["last_login"])

    assert [q["sql"].split()[0] for q in queries] == ["UPDATE"]
    assert entries() == []


def test_an_error_while_writing_a_record_on_the_user_page_leaves_both_flags(
    admin_client, monkeypatch
):
    alice = person("alice")

    def fail(*args, **kwargs):
        raise DatabaseError("record refused")

    monkeypatch.setattr(PersonStatusEntry.objects, "bulk_create", fail)
    with pytest.raises(DatabaseError):
        save_user_page(admin_client, alice, is_active=False, is_superuser=True)

    alice.refresh_from_db()
    assert (alice.is_active, alice.is_superuser) == (True, False)


class StatusPersonProxy(get_user_model()):
    """A host model on the table of the users, defined after the start."""

    class Meta:
        proxy = True
        app_label = get_user_model()._meta.app_label


@pytest.mark.parametrize("model", [get_user_model(), StatusPersonProxy])
def test_a_save_through_a_proxy_writes_one_record_for_each_changed_flag(model):
    alice = person("alice")
    both = model.objects.get(pk=alice.pk)
    both.is_active = False
    both.is_superuser = True
    both.save()
    both.is_superuser = False
    both.save()

    assert entries() == [
        ("alice", "superuser", True, None),
        ("alice", "active", False, None),
        ("alice", "superuser", False, None),
    ]


@pytest.mark.parametrize("model", [get_user_model(), StatusPersonProxy])
def test_create_superuser_through_a_proxy_writes_one_superuser_set(model):
    model.objects.create_superuser("root", password="x")

    assert entries() == [("root", "superuser", True, None)]
