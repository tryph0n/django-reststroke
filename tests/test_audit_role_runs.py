import re
from io import StringIO

import pytest
from arrival_requests import arrival_answer, post_forward
from audit_purge_rows import OLD, SECOND, old_call, pks, plain_row, review
from audit_role_recipe import grants_block, sql_blocks
from django.core.management import call_command
from django.db import ProgrammingError, connection, transaction
from gate_keys import gate_client
from requesters import make_known
from tools import person, search_tool

from reststroke.calls.decisions import decide
from reststroke.models import (
    AuditEntry,
    Call,
    Decision,
    GroupMembershipEntry,
    TeamManagerEntry,
)
from reststroke.statuses import CallStatus

APP_ROLE = re.compile(r"\breststroke_app\b")
AUDIT_TABLES = (
    "reststroke_auditentry",
    "reststroke_toolmarkentry",
    "reststroke_decisionrightentry",
)


def _role_name() -> str:
    """Name the role after the test database: roles are global to the cluster."""
    return f"{connection.settings_dict['NAME']}_app"


def _with_role_name(sql: str) -> str:
    renamed = APP_ROLE.sub(connection.ops.quote_name(_role_name()), sql)
    assert renamed != sql
    return renamed


def _drop_role(cursor) -> None:
    cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [_role_name()])
    if cursor.fetchone():
        role = connection.ops.quote_name(_role_name())
        cursor.execute(f"DROP OWNED BY {role}")
        cursor.execute(f"DROP ROLE {role}")


@pytest.fixture
def app_role(db):
    """Apply the recipe of the audit role page as the superuser, on its own connection.

    The connection commits on its own, so the role exists for the connection of
    the test, which stays in its transaction. The role is global to the cluster:
    the finalizer drops it, with its grants, also when the test or the grants block fails.
    """
    create = _with_role_name(sql_blocks()[0])
    grants = _with_role_name(grants_block())
    setup = connection.copy()
    try:
        with setup.cursor() as cursor:
            _drop_role(cursor)
            cursor.execute(create)
            cursor.execute(grants)
            cursor.execute(grants)
        yield
    finally:
        try:
            setup.rollback()
            with setup.cursor() as cursor:
                _drop_role(cursor)
        finally:
            setup.close()


def _as_app_role():
    with connection.cursor() as cursor:
        cursor.execute(f"SET LOCAL ROLE {connection.ops.quote_name(_role_name())}")


def _refused_by_the_database(sql: str) -> None:
    with (
        pytest.raises(ProgrammingError) as error,
        transaction.atomic(),
        connection.cursor() as cursor,
    ):
        cursor.execute(sql)
    assert "permission denied" in str(error.value)


def _row_count(table: str) -> int:
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT count(*) FROM {table}")
        return cursor.fetchone()[0]


def test_a_call_arrives_is_decided_and_is_forwarded_under_the_role(app_role):
    tool = search_tool()
    make_known(tool)
    decider = person("decider", tool)
    gate = gate_client(enforce_csrf_checks=True)
    _as_app_role()

    call = Call.objects.get(pk=arrival_answer(gate)["call"])
    decide(call, decider, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)
    forwarded = post_forward(call.pk, gate)

    assert forwarded.status_code == 200
    assert Call.objects.get(pk=call.pk).status == CallStatus.FORWARDED
    assert [
        (entry.old_status, entry.new_status)
        for entry in AuditEntry.objects.filter(call=call).order_by("pk")
    ] == [
        ("", CallStatus.PENDING),
        (CallStatus.PENDING, CallStatus.ACCEPTED),
        (CallStatus.ACCEPTED, CallStatus.FORWARDED),
    ]
    assert Decision.objects.filter(call=call, decided_by=decider).count() == 1


def test_the_delete_of_a_tool_a_group_and_an_agent_nulls_the_column_of_their_records(
    app_role, world
):
    tool, group, agent = world["tool"], world["group"], world["agent"]
    alice = world["alice"]
    rows = {
        "mark": plain_row("toolmarkentry", OLD, world),
        "approvals": plain_row("toolapprovalsentry", OLD, world),
        "main_argument": plain_row("toolmainargumententry", OLD, world),
        "review": review(OLD, world),
        "right": plain_row("decisionrightentry", OLD, world),
        "agent_state": plain_row("agentstateentry", OLD, world),
        "membership": GroupMembershipEntry.objects.create(
            created_at=OLD,
            person=alice,
            group=group,
            group_name="deciders",
            added=True,
            actor=alice,
        ),
        "manager": TeamManagerEntry.objects.create(
            created_at=OLD,
            group=group,
            group_name="deciders",
            person=alice,
            named=True,
            actor=alice,
        ),
    }
    nulled = {
        "mark": ["tool_id"],
        "approvals": ["tool_id"],
        "main_argument": ["tool_id"],
        "review": ["tool_id"],
        "right": ["tool_id", "group_id"],
        "agent_state": ["agent_id"],
        "membership": ["group_id"],
        "manager": ["group_id"],
    }
    expected = {}
    for name, row in rows.items():
        values = {
            field.attname: getattr(row, field.attname)
            for field in row._meta.concrete_fields
        }
        assert all(values[column] is not None for column in nulled[name])
        expected[name] = {**values, **dict.fromkeys(nulled[name])}
    _as_app_role()

    tool.delete()
    group.delete()
    agent.delete()

    for name, row in rows.items():
        row.refresh_from_db()
        assert {
            field.attname: getattr(row, field.attname)
            for field in row._meta.concrete_fields
        } == expected[name]


def test_the_database_refuses_update_delete_and_truncate_of_an_audit_table(
    app_role, world
):
    old_call(world, CallStatus.REFUSED)
    plain_row("toolmarkentry", OLD, world)
    plain_row("decisionrightentry", OLD, world)
    rows = {table: _row_count(table) for table in AUDIT_TABLES}
    assert all(rows.values())
    _as_app_role()

    for table in AUDIT_TABLES:
        _refused_by_the_database(f"UPDATE {table} SET id = id")
        _refused_by_the_database(f"DELETE FROM {table}")
        _refused_by_the_database(f"TRUNCATE {table}")

    assert {table: _row_count(table) for table in AUDIT_TABLES} == rows


def test_expire_calls_and_empty_content_run_under_the_role_and_purge_audit_is_refused(
    app_role, world, settings
):
    settings.RESTSTROKE_CONTENT_RETENTION_DAYS = 0
    settings.RESTSTROKE_AUDIT_RETENTION_DAYS = 0
    waiting = old_call(world, CallStatus.PENDING, last=OLD, deadline=OLD)
    finished = old_call(world, CallStatus.REFUSED, last=OLD - SECOND)
    Call.objects.filter(pk=finished.pk).update(arguments={"q": "secret"})
    kept = {model: pks(model) for model in (Call, AuditEntry, Decision)}
    _as_app_role()

    call_command("expire_calls", stdout=StringIO())
    call_command("empty_content", stdout=StringIO())
    with pytest.raises(ProgrammingError) as error:
        call_command("purge_audit", stdout=StringIO())

    assert "permission denied" in str(error.value)
    assert Call.objects.get(pk=waiting.pk).status == CallStatus.EXPIRED
    assert Call.objects.get(pk=finished.pk).arguments is None
    assert (pks(Call), pks(Decision)) == (kept[Call], kept[Decision])
    assert kept[AuditEntry] <= pks(AuditEntry)
