import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import DatabaseError
from django.db.models import ProtectedError
from django.urls import reverse
from tools import named, person, sign_in_filter

from reststroke.models import TeamManager, TeamManagerEntry
from reststroke.right_entries import acting_as

pytestmark = pytest.mark.django_db


class TeamProxy(Group):
    """A host model on the table of the groups, as a team admin would use."""

    class Meta:
        proxy = True
        app_label = "auth"


class NamingProxy(TeamManager):
    """A host model on the table of the namings."""

    class Meta:
        proxy = True
        app_label = "reststroke"


class PersonProxy(get_user_model()):
    """A host model on the table of the users."""

    class Meta:
        proxy = True
        app_label = get_user_model()._meta.app_label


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
        (e.named, e.group_name, e.person.get_username(), e.actor_id)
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
    assert [(e.named, e.group_name, e.person.get_username()) for e in new] == expected
    assert {e.actor_id for e in new} <= {admin_user.pk}
    assert TeamManager.objects.get().person == manager


def save_neither_field(naming, ann, support):
    naming.group, naming.person = support, ann
    naming.save(update_fields=["created_at"])


def save_the_group_only(naming, ann, support):
    naming.group, naming.person = support, ann
    naming.save(update_fields=["group"])


def save_a_new_instance_with_the_key(naming, ann, support):
    TeamManager(pk=naming.pk, person=ann, group=naming.group).save()


def save_a_new_instance_with_the_key_and_the_pair(naming, ann, support):
    TeamManager(pk=naming.pk, person=naming.person, group=naming.group).save()


def save_a_new_instance_with_an_unknown_key(naming, ann, support):
    TeamManager(pk=naming.pk + 1000, person=ann, group=support).save()


def save_a_copy_with_no_key(naming, ann, support):
    naming.pk = None
    naming.group = support
    naming.save()


@pytest.mark.parametrize(
    ("save", "expected_records", "stored_pairs"),
    [
        pytest.param(
            save_neither_field, [], [("sales", "boss")], id="update_fields_neither"
        ),
        pytest.param(
            save_the_group_only,
            [(False, "sales", "boss", None), (True, "support", "boss", None)],
            [("support", "boss")],
            id="update_fields_group",
        ),
        pytest.param(
            save_a_new_instance_with_the_key,
            [(False, "sales", "boss", None), (True, "sales", "ann", None)],
            [("sales", "ann")],
            id="new_instance_new_manager",
        ),
        pytest.param(
            save_a_new_instance_with_the_key_and_the_pair,
            [],
            [("sales", "boss")],
            id="new_instance_same_pair",
        ),
        pytest.param(
            save_a_copy_with_no_key,
            [(True, "support", "boss", None)],
            [("sales", "boss"), ("support", "boss")],
            id="copy_with_no_key",
        ),
        pytest.param(
            save_a_new_instance_with_an_unknown_key,
            [(True, "support", "ann", None)],
            [("sales", "boss"), ("support", "ann")],
            id="new_instance_unknown_key",
        ),
    ],
)
def test_a_save_in_code_records_the_change_that_it_stores(
    sales, support, boss, save, expected_records, stored_pairs
):
    naming = TeamManager.objects.create(person=boss, group=sales)

    save(naming, person("ann"), support)

    assert entries()[1:] == expected_records
    assert (
        sorted(
            (n.group.name, n.person.get_username()) for n in TeamManager.objects.all()
        )
        == stored_pairs
    )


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


@pytest.mark.parametrize(
    "delete",
    [
        pytest.param(lambda naming: naming.delete(), id="model_instance"),
        pytest.param(
            lambda naming: NamingProxy.objects.get(pk=naming.pk).delete(),
            id="proxy_instance",
        ),
        pytest.param(
            lambda naming: NamingProxy.objects.filter(pk=naming.pk).delete(),
            id="proxy_queryset",
        ),
    ],
)
def test_a_delete_in_code_writes_one_removed_with_no_person_who_acted(
    sales, boss, delete
):
    delete(TeamManager.objects.create(person=boss, group=sales))

    assert entries() == [
        (True, "sales", "boss", None),
        (False, "sales", "boss", None),
    ]
    assert not TeamManager.objects.exists()


def delete_on_the_page(client, group):
    client.post(reverse("admin:auth_group_delete", args=[group.pk]), {"post": "yes"})


def delete_selected(client, group):
    client.post(
        reverse("admin:auth_group_changelist"),
        {"action": "delete_selected", "_selected_action": [group.pk], "post": "yes"},
    )


def delete_through_a_proxy(client, group):
    TeamProxy.objects.get(pk=group.pk).delete()


@pytest.mark.parametrize(
    "delete",
    [
        pytest.param(delete_on_the_page, id="admin_delete_page"),
        pytest.param(delete_selected, id="admin_delete_selected"),
        pytest.param(delete_through_a_proxy, id="proxy_in_code"),
    ],
)
def test_the_delete_of_a_group_writes_one_removed_for_each_naming_with_no_actor(
    admin_client, sales, support, boss, delete
):
    TeamManager.objects.create(person=boss, group=sales)
    TeamManager.objects.create(person=person("ann"), group=sales)
    TeamManager.objects.create(person=boss, group=support)
    before = TeamManagerEntry.objects.count()

    delete(admin_client, sales)

    new = TeamManagerEntry.objects.order_by("pk")[before:]
    assert sorted(
        (e.named, e.group_id, e.group_name, e.person.get_username(), e.actor_id)
        for e in new
    ) == [
        (False, None, "sales", "ann", None),
        (False, None, "sales", "boss", None),
    ]
    assert [(n.group, n.person) for n in TeamManager.objects.all()] == [(support, boss)]


@pytest.mark.parametrize(
    ("sign_in", "protected_by"),
    [
        pytest.param("boss", "TeamManagerEntry.person", id="manager"),
        pytest.param("ann", "TeamManagerEntry.actor", id="actor"),
    ],
)
def test_a_person_whom_a_record_cites_cannot_be_deleted_and_nothing_changes(
    sales, boss, sign_in, protected_by
):
    ann = person("ann")
    with acting_as(ann):
        TeamManager.objects.create(person=boss, group=sales)
    cited = named(sign_in)

    with pytest.raises(ProtectedError, match=protected_by):
        cited.delete()

    assert sorted(user.get_username() for user in get_user_model().objects.all()) == [
        "ann",
        "boss",
    ]
    assert [(n.group, n.person) for n in TeamManager.objects.all()] == [(sales, boss)]
    assert entries() == [(True, "sales", "boss", ann.pk)]


@pytest.mark.parametrize(
    "user_model",
    [
        pytest.param(get_user_model(), id="user_model"),
        pytest.param(PersonProxy, id="proxy"),
    ],
)
def test_the_delete_of_a_manager_whom_no_record_cites_writes_one_removed_with_no_manager(
    sales, boss, user_model
):
    TeamManager.objects.bulk_create([TeamManager(person=boss, group=sales)])

    user_model.objects.get(pk=boss.pk).delete()

    assert [
        (e.named, e.group, e.group_name, e.person_id, e.actor_id)
        for e in TeamManagerEntry.objects.all()
    ] == [(False, sales, "sales", None, None)]
    assert not TeamManager.objects.exists()
    assert not get_user_model().objects.filter(**sign_in_filter("boss")).exists()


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
