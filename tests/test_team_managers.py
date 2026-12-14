import pytest
from django.contrib.auth.models import Group
from django.db.models import ProtectedError
from django.urls import reverse
from tools import person

from reststroke.models import TeamManager
from reststroke.rights import persons_with_visible_counts


def names(reader):
    return {user.username for user in persons_with_visible_counts(reader)}


@pytest.fixture
def sales(db):
    return Group.objects.create(name="sales")


@pytest.fixture
def support(db):
    return Group.objects.create(name="support")


def manage(user, *groups):
    for group in groups:
        TeamManager.objects.create(person=user, group=group)


def test_a_manager_sees_every_member_of_the_team_active_or_not_and_no_other(
    sales, support
):
    boss = person("boss")
    person("ann", groups=[sales])
    person("left-company", groups=[sales], is_active=False)
    person("bob", groups=[support])
    person("nobody")
    manage(boss, sales)

    assert names(boss) == {"ann", "left-company"}


def test_two_managers_of_one_team_each_see_its_members(sales):
    first, second = person("first"), person("second")
    person("ann", groups=[sales])
    manage(first, sales)
    manage(second, sales)

    assert names(first) == {"ann"}
    assert names(second) == {"ann"}


def test_a_manager_of_two_teams_sees_the_members_of_both(sales, support):
    boss = person("boss")
    person("ann", groups=[sales])
    person("bob", groups=[support])
    manage(boss, sales, support)

    assert names(boss) == {"ann", "bob"}


def test_a_manager_who_is_a_member_sees_their_own_figures_once(sales):
    boss = person("boss", groups=[sales])
    person("ann", groups=[sales])
    manage(boss, sales)

    assert sorted(user.username for user in persons_with_visible_counts(boss)) == [
        "ann",
        "boss",
    ]


@pytest.mark.parametrize(
    "reader",
    [
        pytest.param({}, id="member-who-manages-nothing"),
        pytest.param({"is_active": False}, id="inactive-manager"),
    ],
)
def test_a_reader_without_an_active_management_sees_nobody(sales, reader):
    user = person("reader", groups=[sales], **reader)
    person("ann", groups=[sales])
    if reader:
        manage(user, sales)

    assert names(user) == set()


def test_an_active_superuser_who_manages_no_team_sees_every_person(sales):
    root = person("root", is_superuser=True)
    person("ann", groups=[sales])
    person("nobody")

    assert names(root) == {"root", "ann", "nobody"}


def test_an_inactive_superuser_sees_nobody(sales):
    root = person("root", is_superuser=True, is_active=False)
    person("ann", groups=[sales])

    assert names(root) == set()


def test_the_answer_follows_each_change_at_once(sales):
    boss = person("boss")
    ann = person("ann", groups=[sales])
    link = TeamManager.objects.create(person=boss, group=sales)
    assert names(boss) == {"ann"}

    ann.groups.remove(sales)
    assert names(boss) == set()

    ann.groups.add(sales)
    assert names(boss) == {"ann"}

    link.delete()
    assert names(boss) == set()

    manage(boss, sales)
    sales.delete()
    assert names(boss) == set()
    assert not TeamManager.objects.exists()


def test_a_manager_whom_a_record_cites_cannot_be_deleted(sales):
    boss = person("boss")
    manage(boss, sales)

    with pytest.raises(ProtectedError):
        boss.delete()

    assert TeamManager.objects.get().person == boss


def test_a_superuser_names_a_manager_in_the_admin(admin_client, sales):
    boss = person("boss")

    response = admin_client.post(
        reverse("admin:reststroke_teammanager_add"),
        {"group": sales.pk, "person": boss.pk},
    )

    assert response.status_code == 302
    assert TeamManager.objects.filter(person=boss, group=sales).count() == 1
