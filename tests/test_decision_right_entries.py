import pytest
from django.contrib.auth.models import Group
from django.db import DatabaseError
from django.db.models import ProtectedError
from django.urls import reverse

from reststroke.models import (
    DecisionRight,
    DecisionRightEntry,
    OwnCallRight,
    Tool,
)

pytestmark = pytest.mark.django_db

KINDS = [
    pytest.param(DecisionRight, "decide", id="decide"),
    pytest.param(OwnCallRight, "decide_own", id="decide_own"),
]


@pytest.fixture
def tool():
    return Tool.objects.create(server="docs", name="search")


@pytest.fixture
def deciders():
    return Group.objects.create(name="deciders")


@pytest.fixture
def auditors():
    return Group.objects.create(name="auditors")


def url(model, page, *args):
    return reverse(f"admin:reststroke_{model._meta.model_name}_{page}", args=args)


def entries():
    return [
        (e.kind, e.granted, e.server_name, e.tool_name, e.group_name, e.actor_id)
        for e in DecisionRightEntry.objects.all()
    ]


@pytest.mark.parametrize(("model", "kind"), KINDS)
def test_an_addition_writes_one_granted_record_with_the_person(
    admin_client, admin_user, tool, deciders, model, kind
):
    admin_client.post(url(model, "add"), {"tool": tool.pk, "group": deciders.pk})
    assert entries() == [(kind, True, "docs", "search", "deciders", admin_user.pk)]


@pytest.mark.parametrize(
    ("moves", "expected"),
    [
        pytest.param(
            "group",
            [("decide", False, "deciders"), ("decide", True, "auditors")],
            id="new_group",
        ),
        pytest.param("none", [], id="no_change"),
    ],
)
def test_a_change_of_the_pair_removes_the_old_and_grants_the_new(
    admin_client, tool, deciders, auditors, moves, expected
):
    right = DecisionRight.objects.create(tool=tool, group=deciders)
    new_group = auditors if moves == "group" else deciders
    admin_client.post(
        url(DecisionRight, "change", right.pk),
        {"tool": tool.pk, "group": new_group.pk},
    )
    assert [(e[0], e[1], e[4]) for e in entries()] == expected
    assert DecisionRight.objects.get().group == new_group


@pytest.mark.parametrize(("model", "kind"), KINDS)
def test_the_delete_page_and_delete_selected_write_one_removed_for_each_right(
    admin_client, admin_user, tool, deciders, auditors, model, kind
):
    page_right = model.objects.create(tool=tool, group=deciders)
    admin_client.post(url(model, "delete", page_right.pk), {"post": "yes"})
    assert entries() == [(kind, False, "docs", "search", "deciders", admin_user.pk)]

    rights = [
        model.objects.create(tool=tool, group=deciders),
        model.objects.create(tool=tool, group=auditors),
    ]
    admin_client.post(
        url(model, "changelist"),
        {
            "action": "delete_selected",
            "_selected_action": [r.pk for r in rights],
            "post": "yes",
        },
    )
    assert sorted(entries()[1:]) == [
        (kind, False, "docs", "search", "auditors", admin_user.pk),
        (kind, False, "docs", "search", "deciders", admin_user.pk),
    ]
    assert not model.objects.exists()


def test_an_error_while_writing_a_record_leaves_the_rights(
    admin_client, tool, deciders, auditors, monkeypatch
):
    rights = [
        DecisionRight.objects.create(tool=tool, group=deciders),
        DecisionRight.objects.create(tool=tool, group=auditors),
    ]
    real_create = DecisionRightEntry.objects.create
    calls = []

    def fail_on_the_second(**fields):
        calls.append(fields)
        if len(calls) == 2:
            raise DatabaseError("record refused")
        return real_create(**fields)

    monkeypatch.setattr(DecisionRightEntry.objects, "create", fail_on_the_second)
    with pytest.raises(DatabaseError):
        admin_client.post(
            url(DecisionRight, "changelist"),
            {
                "action": "delete_selected",
                "_selected_action": [r.pk for r in rights],
                "post": "yes",
            },
        )
    assert DecisionRight.objects.count() == 2
    assert not DecisionRightEntry.objects.exists()


def test_a_group_deleted_in_the_admin_removes_its_rights_with_no_person(
    admin_client, tool, deciders, auditors
):
    other = Tool.objects.create(server="docs", name="write")
    DecisionRight.objects.create(tool=tool, group=deciders)
    DecisionRight.objects.create(tool=other, group=deciders)
    OwnCallRight.objects.create(tool=tool, group=deciders)
    DecisionRight.objects.create(tool=tool, group=auditors)

    admin_client.post(
        reverse("admin:auth_group_delete", args=[deciders.pk]), {"post": "yes"}
    )

    assert sorted(entries()) == [
        ("decide", False, "docs", "search", "deciders", None),
        ("decide", False, "docs", "write", "deciders", None),
        ("decide_own", False, "docs", "search", "deciders", None),
    ]
    assert [e.group_id for e in DecisionRightEntry.objects.all()] == [None] * 3
    assert DecisionRight.objects.get().group == auditors


def test_a_tool_deleted_takes_its_rights_with_a_record_that_keeps_the_names(
    tool, deciders
):
    DecisionRight.objects.create(tool=tool, group=deciders)
    OwnCallRight.objects.create(tool=tool, group=deciders)

    tool.delete()

    assert sorted(entries()) == [
        ("decide", False, "docs", "search", "deciders", None),
        ("decide_own", False, "docs", "search", "deciders", None),
    ]
    assert [e.tool_id for e in DecisionRightEntry.objects.all()] == [None, None]


def test_a_user_who_acted_cannot_be_deleted(admin_client, admin_user, tool, deciders):
    admin_client.post(
        url(DecisionRight, "add"), {"tool": tool.pk, "group": deciders.pk}
    )

    with pytest.raises(ProtectedError, match=r"'DecisionRightEntry\.actor'"):
        admin_user.delete()

    assert DecisionRightEntry.objects.get().actor == admin_user
