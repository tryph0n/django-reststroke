from functools import partial

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import IntegrityError, transaction
from django.urls import reverse
from tools import person

from reststroke.models import (
    Agent,
    AgentSession,
    AgentStateEntry,
    AppendOnlyError,
    AuditEntry,
    Call,
    DecisionRightEntry,
    GroupMembershipEntry,
    PersonStatusEntry,
    RuleActivation,
    RuleRemoval,
    RuleVersion,
    TeamManagerEntry,
    Tool,
    ToolApprovalsEntry,
    ToolMainArgumentEntry,
    ToolMarkEntry,
    ToolReview,
)
from reststroke.statuses import CallStatus

MODELS = (
    "auditentry",
    "toolmarkentry",
    "toolapprovalsentry",
    "toolmainargumententry",
    "ruleactivation",
    "ruleremoval",
    "ruleversion",
    "toolreview",
    "decisionrightentry",
    "groupmembershipentry",
    "personstatusentry",
    "teammanagerentry",
    "agentstateentry",
)


@pytest.fixture
def rows(db):
    alice = person(
        "alice", first_name="Alice", last_name="A", email="alice@example.test"
    )
    bob = person("bob", first_name="Bob", last_name="B", email="bob@example.test")
    agent = Agent.objects.create(name="helper")
    tool = Tool.objects.create(server="docs", name="search")
    call = Call.objects.create(
        agent=agent,
        requester=alice,
        tool=tool,
        tool_name="search",
        server_name="docs",
        session=AgentSession.objects.create(agent=agent, reference="s-1"),
        origin_reference="o-1",
        fingerprint="f" * 64,
    )
    return {
        "auditentry": AuditEntry.objects.create(
            call=call, actor=bob, new_status=CallStatus.PENDING
        ),
        "toolmarkentry": ToolMarkEntry.objects.create(
            tool=tool,
            server_name="docs",
            tool_name="search",
            actor=alice,
            sends_data_out=True,
        ),
        "toolapprovalsentry": ToolApprovalsEntry.objects.create(
            tool=tool,
            server_name="docs",
            tool_name="search",
            actor=alice,
            approvals_needed=2,
        ),
        "toolmainargumententry": ToolMainArgumentEntry.objects.create(
            tool=tool,
            server_name="docs",
            tool_name="search",
            actor=alice,
            old_argument="",
            old_is_target=False,
            new_argument="query",
            new_is_target=True,
        ),
        "toolreview": ToolReview.objects.create(
            tool=tool,
            server_name="docs",
            tool_name="search",
            actor=alice,
            fingerprint="a" * 64,
        ),
        "ruleactivation": RuleActivation.objects.create(
            rule="1", actor=bob, author=alice, by_superuser_alone=False
        ),
        "ruleremoval": RuleRemoval.objects.create(
            rule="1", server_name="docs", tool_name="search", person=alice, actor=bob
        ),
        "decisionrightentry": DecisionRightEntry.objects.create(
            kind=DecisionRightEntry.Kind.DECIDE,
            granted=True,
            tool=tool,
            server_name="docs",
            tool_name="search",
            group=Group.objects.create(name="deciders"),
            group_name="deciders",
            actor=bob,
        ),
        "groupmembershipentry": GroupMembershipEntry.objects.create(
            person=alice, group=None, group_name="deciders", added=True, actor=bob
        ),
        "personstatusentry": PersonStatusEntry.objects.create(
            person=alice, flag=PersonStatusEntry.Flag.ACTIVE, is_set=False, actor=bob
        ),
        "teammanagerentry": TeamManagerEntry.objects.create(
            group=None, group_name="deciders", person=alice, named=True, actor=bob
        ),
        "agentstateentry": AgentStateEntry.objects.create(
            agent=agent, agent_name="helper", is_active=False, actor=alice
        ),
        "ruleversion": RuleVersion.objects.create(
            rule="1", number=1, effect="accept", author=alice
        ),
    }


def _attempts(row, copy):
    model = type(row)
    return (
        row.save,
        row.delete,
        partial(model.objects.update, created_at=row.created_at),
        model.objects.all().delete,
        partial(model.objects.bulk_update, [row], ["created_at"]),
        partial(
            model.objects.bulk_create,
            [copy],
            update_conflicts=True,
            unique_fields=["id"],
            update_fields=["created_at"],
        ),
        partial(model.objects.filter(pk=row.pk).update, created_at=row.created_at),
        partial(model.objects.get(pk=row.pk).save, update_fields=["created_at"]),
    )


def test_no_audit_row_changes_or_goes_through_the_orm(rows):
    for row in rows.values():
        model = type(row)
        before = list(model.objects.values())
        copy = model(**{f.attname: getattr(row, f.attname) for f in model._meta.fields})
        for attempt in _attempts(row, copy):
            with pytest.raises(AppendOnlyError):
                attempt()
        # A new instance with the pk of a row must not update that row.
        with pytest.raises(IntegrityError), transaction.atomic():
            copy.save()
        assert list(model.objects.values()) == before


def test_the_audit_admin_is_read_only(admin_client, rows):
    for name in MODELS:
        pk = rows[name].pk
        changelist = reverse(f"admin:reststroke_{name}_changelist")
        assert admin_client.get(changelist).status_code == 200
        assert admin_client.get(f"{changelist}?q=").status_code == 200
        page = reverse(f"admin:reststroke_{name}_change", args=[pk])
        assert admin_client.get(page).status_code == 200
        assert admin_client.post(page, {}).status_code == 403
        delete = reverse(f"admin:reststroke_{name}_delete", args=[pk])
        assert admin_client.get(delete).status_code == 403
        assert admin_client.post(delete, {"post": "yes"}).status_code == 403
        assert (
            admin_client.get(reverse(f"admin:reststroke_{name}_add")).status_code == 403
        )
        response = admin_client.post(
            changelist,
            {"action": "delete_selected", "_selected_action": [pk], "post": "yes"},
        )
        assert response.status_code == 200
        assert type(rows[name]).objects.filter(pk=pk).exists()


def test_the_audit_and_call_admins_show_users_with_no_name_and_no_email(
    admin_client, rows
):
    get_user_model().objects.update(first_name="", last_name="", email="")
    call = rows["auditentry"].call
    urls = [
        reverse("admin:reststroke_call_changelist"),
        reverse("admin:reststroke_call_change", args=[call.pk]),
    ]
    for name in MODELS:
        urls.append(reverse(f"admin:reststroke_{name}_changelist"))
        urls.append(reverse(f"admin:reststroke_{name}_change", args=[rows[name].pk]))
    for url in urls:
        assert admin_client.get(url).status_code == 200
