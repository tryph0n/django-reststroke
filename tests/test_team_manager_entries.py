import pytest
from django.contrib.auth.models import Group
from django.db import DatabaseError
from django.urls import reverse
from tools import person

from reststroke.models import TeamManager, TeamManagerEntry

pytestmark = pytest.mark.django_db


@pytest.fixture
def sales():
    return Group.objects.create(name="sales")


@pytest.fixture
def support():
    return Group.objects.create(name="support")


@pytest.fixture
def boss():
    return person("boss")


def url(page, *args):
    return reverse(f"admin:reststroke_teammanager_{page}", args=args)


def entries():
    return [
        (e.named, e.group_name, e.person.username, e.actor_id)
        for e in TeamManagerEntry.objects.select_related("person")
    ]


def test_an_addition_in_the_admin_writes_one_named_with_the_person_who_acted(
    admin_client, admin_user, sales, boss
):
    admin_client.post(url("add"), {"group": sales.pk, "person": boss.pk})

    assert entries() == [(True, "sales", "boss", admin_user.pk)]
    assert TeamManagerEntry.objects.get().group == sales


def test_a_naming_made_in_code_writes_one_named_with_no_person_who_acted(sales, boss):
    TeamManager.objects.create(person=boss, group=sales)

    assert entries() == [(True, "sales", "boss", None)]


@pytest.mark.parametrize(
    ("move_to", "expected"),
    [
        pytest.param(
            "group",
            [(False, "sales", "boss"), (True, "support", "boss")],
            id="new_team",
        ),
        pytest.param(
            "person",
            [(False, "sales", "boss"), (True, "sales", "ann")],
            id="new_manager",
        ),
        pytest.param("none", [], id="same_pair"),
    ],
)
def test_a_change_of_the_pair_removes_the_old_and_names_the_new(
    admin_client, admin_user, sales, support, boss, move_to, expected
):
    ann = person("ann")
    naming = TeamManager.objects.create(person=boss, group=sales)
    before = TeamManagerEntry.objects.count()
    group = support if move_to == "group" else sales
    manager = ann if move_to == "person" else boss

    admin_client.post(
        url("change", naming.pk), {"group": group.pk, "person": manager.pk}
    )

    new = TeamManagerEntry.objects.order_by("pk")[before:]
    assert [(e.named, e.group_name, e.person.username) for e in new] == expected
    assert {e.actor_id for e in new} <= {admin_user.pk}
    assert TeamManager.objects.get().person == manager


def test_the_delete_page_and_delete_selected_write_one_removed_for_each_naming(
    admin_client, admin_user, sales, support, boss
):
    page_naming = TeamManager.objects.create(person=boss, group=sales)
    admin_client.post(url("delete", page_naming.pk), {"post": "yes"})
    assert entries()[1:] == [(False, "sales", "boss", admin_user.pk)]

    namings = [
        TeamManager.objects.create(person=boss, group=sales),
        TeamManager.objects.create(person=boss, group=support),
    ]
    admin_client.post(
        url("changelist"),
        {
            "action": "delete_selected",
            "_selected_action": [n.pk for n in namings],
            "post": "yes",
        },
    )

    assert sorted(entries()[4:]) == [
        (False, "sales", "boss", admin_user.pk),
        (False, "support", "boss", admin_user.pk),
    ]
    assert not TeamManager.objects.exists()


def test_a_delete_in_code_writes_one_removed_with_no_person_who_acted(sales, boss):
    TeamManager.objects.create(person=boss, group=sales).delete()

    assert entries() == [
        (True, "sales", "boss", None),
        (False, "sales", "boss", None),
    ]


def test_a_save_of_a_naming_that_a_delete_removed_stores_nothing(sales, boss):
    stale = TeamManager.objects.create(person=boss, group=sales)
    TeamManager.objects.filter(pk=stale.pk).delete()

    stale.save()

    assert not TeamManager.objects.exists()
    assert [e[0] for e in entries()] == [True, False]


def test_an_error_while_writing_a_record_leaves_the_naming_in_code(
    sales, support, boss, monkeypatch
):
    naming = TeamManager.objects.create(person=boss, group=sales)
    before = TeamManagerEntry.objects.count()

    def refuse(**fields):
        raise DatabaseError("record refused")

    monkeypatch.setattr(TeamManagerEntry.objects, "create", refuse)
    naming.group = support
    with pytest.raises(DatabaseError):
        naming.save()
    with pytest.raises(DatabaseError):
        TeamManager.objects.create(person=boss, group=support)

    assert [(n.group, n.person) for n in TeamManager.objects.all()] == [(sales, boss)]
    assert TeamManagerEntry.objects.count() == before


def test_an_error_while_writing_a_record_leaves_the_namings_of_delete_selected(
    admin_client, sales, support, boss, monkeypatch
):
    namings = [
        TeamManager.objects.create(person=boss, group=sales),
        TeamManager.objects.create(person=boss, group=support),
    ]
    before = TeamManagerEntry.objects.count()
    real_create = TeamManagerEntry.objects.create
    calls = []

    def fail_on_the_second(**fields):
        calls.append(fields)
        if len(calls) == 2:
            raise DatabaseError("record refused")
        return real_create(**fields)

    monkeypatch.setattr(TeamManagerEntry.objects, "create", fail_on_the_second)
    with pytest.raises(DatabaseError):
        admin_client.post(
            url("changelist"),
            {
                "action": "delete_selected",
                "_selected_action": [n.pk for n in namings],
                "post": "yes",
            },
        )

    assert TeamManager.objects.count() == 2
    assert TeamManagerEntry.objects.count() == before
