import pytest
from django.contrib.auth.models import Group
from django.db import DatabaseError, models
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


def right_form(tool, group, level=0):
    return {"tool": tool.pk, "group": group.pk, "level": level}


def levels():
    return [(e.kind, e.granted, e.level) for e in DecisionRightEntry.objects.all()]


def entries():
    return [
        (e.kind, e.granted, e.server_name, e.tool_name, e.group_name, e.actor_id)
        for e in DecisionRightEntry.objects.all()
    ]


@pytest.mark.parametrize(("model", "kind"), KINDS)
def test_an_addition_writes_one_granted_record_with_the_person(
    admin_client, admin_user, tool, deciders, model, kind
):
    admin_client.post(url(model, "add"), right_form(tool, deciders, level=2))
    assert entries() == [(kind, True, "docs", "search", "deciders", admin_user.pk)]
    assert levels() == [(kind, True, 2 if model is DecisionRight else None)]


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
        right_form(tool, new_group),
    )
    assert [(e[0], e[1], e[4]) for e in entries()] == expected
    assert DecisionRight.objects.get().group == new_group


def test_a_change_of_the_level_alone_removes_the_old_level_and_grants_the_new(
    admin_client, admin_user, tool, deciders
):
    right = DecisionRight.objects.create(tool=tool, group=deciders, level=2)
    admin_client.post(
        url(DecisionRight, "change", right.pk), right_form(tool, deciders, level=3)
    )
    assert levels() == [("decide", False, 2), ("decide", True, 3)]
    assert [e.actor_id for e in DecisionRightEntry.objects.all()] == [admin_user.pk] * 2
    assert DecisionRight.objects.get().level == 3


def test_the_admin_refuses_a_negative_level(admin_client, tool, deciders):
    response = admin_client.post(
        url(DecisionRight, "add"), right_form(tool, deciders, level=-1)
    )
    assert response.context["adminform"].form.errors["level"]
    assert not DecisionRight.objects.exists()
    assert not DecisionRightEntry.objects.exists()


def test_a_delete_records_the_level_as_stored(admin_client, tool, deciders):
    right = DecisionRight.objects.create(tool=tool, group=deciders, level=3)
    admin_client.post(url(DecisionRight, "delete", right.pk), {"post": "yes"})
    assert levels() == [("decide", False, 3)]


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
    admin_client.post(url(DecisionRight, "add"), right_form(tool, deciders))

    with pytest.raises(ProtectedError, match=r"'DecisionRightEntry\.actor'"):
        admin_user.delete()

    assert DecisionRightEntry.objects.get().actor == admin_user


class HiddenRights(models.Manager):
    """A default manager that returns no right, as a host manager may filter."""

    def get_queryset(self):
        return super().get_queryset().none()


class DecisionRightProxy(DecisionRight):
    """A host model on the table of the decision rights."""

    class Meta:
        proxy = True
        app_label = "reststroke"


class HiddenDecisionRightProxy(DecisionRight):
    """A proxy whose default manager does not return the right."""

    objects = HiddenRights()

    class Meta:
        proxy = True
        app_label = "reststroke"


class OwnCallRightProxy(OwnCallRight):
    """A host model on the table of the own-call rights."""

    class Meta:
        proxy = True
        app_label = "reststroke"


class HiddenOwnCallRightProxy(OwnCallRight):
    """A proxy whose default manager does not return the right."""

    objects = HiddenRights()

    class Meta:
        proxy = True
        app_label = "reststroke"


def delete_one(model, right):
    model._base_manager.get(pk=right.pk).delete()


def delete_in_queryset(model, right):
    model._base_manager.filter(pk=right.pk).delete()


@pytest.mark.parametrize(
    ("model", "kind", "delete"),
    [
        pytest.param(DecisionRight, "decide", delete_one, id="model_instance"),
        pytest.param(DecisionRightProxy, "decide", delete_one, id="decide_instance"),
        pytest.param(
            DecisionRightProxy, "decide", delete_in_queryset, id="decide_queryset"
        ),
        pytest.param(
            HiddenDecisionRightProxy, "decide", delete_one, id="decide_hidden_instance"
        ),
        pytest.param(
            HiddenDecisionRightProxy,
            "decide",
            delete_in_queryset,
            id="decide_hidden_queryset",
        ),
        pytest.param(OwnCallRightProxy, "decide_own", delete_one, id="own_instance"),
        pytest.param(
            OwnCallRightProxy, "decide_own", delete_in_queryset, id="own_queryset"
        ),
        pytest.param(
            HiddenOwnCallRightProxy, "decide_own", delete_one, id="own_hidden_instance"
        ),
        pytest.param(
            HiddenOwnCallRightProxy,
            "decide_own",
            delete_in_queryset,
            id="own_hidden_queryset",
        ),
    ],
)
def test_a_delete_through_a_proxy_of_a_right_writes_one_removed_with_no_person(
    tool, deciders, model, kind, delete
):
    concrete = model._meta.concrete_model
    right = concrete.objects.create(tool=tool, group=deciders)

    delete(model, right)

    assert entries() == [(kind, False, "docs", "search", "deciders", None)]
    assert not concrete.objects.exists()
