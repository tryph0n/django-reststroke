import pytest
from agents import agent_key, make_agent
from django.contrib.auth.models import Permission
from django.db import DatabaseError, connection
from django.test import override_settings
from tools import person, reviewed_tool, search_tool

from reststroke.calls.arrivals import receive_call
from reststroke.calls.decisions import decide
from reststroke.calls.forwards import forward_call
from reststroke.models import AuditEntry, Call, Decision
from reststroke.rights import (
    SUPERUSER_ONLY_CALL_RIGHT,
    SUPERUSER_ONLY_DECISION,
    call_right_and_fact,
    target_fact,
)
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

PENDING = CallStatus.PENDING
ACCEPTED = CallStatus.ACCEPTED
FORWARDED = CallStatus.FORWARDED
RECORD = {"record": "r1"}


def arrive(requester, tool="search", arguments=None):
    return receive_call(
        agent_key=agent_key("assistant"),
        requester=requester,
        server="docs",
        tool=tool,
        session_reference="session-1",
        origin_reference="origin-1",
        arguments=arguments or {},
    )


def read_tool():
    return reviewed_tool(
        server="docs",
        name="read",
        sends_data_out=False,
        arguments={"record": {"type": "string", "target": True}},
    )


def visibility(function):
    return override_settings(
        RESTSTROKE_TARGET_VISIBILITY={"docs/read": f"{__name__}.{function}"}
    )


def sees_with_the_view_permission(user, target):
    # get_all_permissions() fills the permission caches of the user object.
    return "reststroke.view_call" in user.get_all_permissions()


def fails_without_the_status(user, target):
    if user.is_superuser:
        return True
    with connection.cursor() as cursor:
        cursor.execute("SELECT * FROM no_such_table")


def trail(call):
    return [
        (
            entry.old_status,
            entry.new_status,
            entry.actor and entry.actor.get_username(),
            entry.reason_code,
        )
        for entry in call.audit_entries.order_by("pk")
    ]


@visibility("sees_with_the_view_permission")
def test_a_superuser_with_no_right_who_calls_and_decides_leaves_the_fact_at_each_step():
    make_agent()
    read_tool()
    root = person("root", is_superuser=True)
    call = arrive("root", "read", RECORD)

    decide(call, root, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)
    forward_call(call.pk)

    assert trail(call) == [
        ("", PENDING, None, ""),
        (PENDING, PENDING, None, "superuser_only_target"),
        (PENDING, PENDING, None, "superuser_only_call_right"),
        (PENDING, ACCEPTED, "root", ""),
        (ACCEPTED, ACCEPTED, "root", "superuser_only_decision"),
        (ACCEPTED, FORWARDED, None, ""),
        (FORWARDED, FORWARDED, None, "superuser_only_call_right"),
        (FORWARDED, FORWARDED, None, "superuser_only_decision"),
        (FORWARDED, FORWARDED, None, "superuser_only_target"),
    ]
    named = AuditEntry.objects.filter(call=call, person__isnull=False)
    assert [(e.reason_code, e.person) for e in named] == [
        (SUPERUSER_ONLY_DECISION, root),
        (SUPERUSER_ONLY_DECISION, root),
    ]


@visibility("sees_with_the_view_permission")
def test_a_superuser_who_sees_the_targets_without_the_status_gets_no_target_fact():
    tool = read_tool()
    root = person("root", is_superuser=True)
    root.user_permissions.add(Permission.objects.get(codename="view_call"))

    assert target_fact(root, tool, RECORD) is None


@visibility("fails_without_the_status")
def test_a_target_function_that_fails_without_the_status_keeps_the_answer_and_the_fact(
    caplog,
):
    make_agent()
    read_tool()
    person("root", is_superuser=True)

    call = arrive("root", "read", RECORD)

    assert trail(call) == [
        ("", PENDING, None, ""),
        (PENDING, PENDING, None, "superuser_only_target"),
        (PENDING, PENDING, None, "superuser_only_call_right"),
    ]
    assert [(r.name, r.levelname) for r in caplog.records] == [
        ("reststroke.rights", "WARNING")
    ]


@visibility("fails_without_the_status")
def test_a_target_function_that_fails_at_the_forward_names_the_call_in_its_log_line(
    caplog,
):
    make_agent()
    read_tool()
    root = person("root", is_superuser=True)
    call = arrive("root", "read", RECORD)
    decide(call, root, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)
    caplog.clear()

    forward_call(call.pk)

    [record] = [r for r in caplog.records if r.name == "reststroke.rights"]
    fields = {k: v for k, v in vars(record).items() if k.startswith("reststroke_")}
    assert fields == {
        "reststroke_event": "target_function_failed",
        "reststroke_call_id": str(call.pk),
        "reststroke_stable_id": str(call.stable_id),
        "reststroke_tool": "docs/read",
        "reststroke_error_type": "ProgrammingError",
        "reststroke_reason_code": "superuser_only_target",
    }


def test_a_call_made_with_only_the_right_to_decide_has_an_entry_that_says_so():
    make_agent()
    person("manager", search_tool())

    call = arrive("manager")

    assert trail(call) == [
        ("", PENDING, None, ""),
        (PENDING, PENDING, None, "call_right_from_decision_right"),
    ]


def test_a_call_above_the_rights_that_a_superuser_with_the_right_accepts_has_no_fact():
    make_agent()
    tool = search_tool()
    person("nobody")
    root = person("root", tool, is_superuser=True)
    call = arrive("nobody")

    decide(call, root, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)
    forward_call(call.pk)

    assert trail(call) == [
        ("", PENDING, None, ""),
        (PENDING, ACCEPTED, "root", ""),
        (ACCEPTED, FORWARDED, None, ""),
    ]


@pytest.mark.parametrize(
    "fields",
    [{}, {"is_superuser": True, "is_active": False}],
    ids=["no_right", "inactive_superuser"],
)
def test_a_person_without_the_right_to_make_calls_gets_no_fact(fields):
    tool = search_tool()
    user = person("nobody", **fields)

    assert call_right_and_fact(user, tool) == (False, None)


def nothing(root):
    return None


def waiting(root):
    return arrive("root")


def accepted(root):
    call = arrive("root")
    decide(call, root, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)
    return call


def arrival_step(root, call):
    arrive("root")


def decision_step(root, call):
    decide(call, root, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint)


def forward_step(root, call):
    forward_call(call.pk)


def stored():
    return (
        list(Call.objects.values_list("status", flat=True)),
        AuditEntry.objects.count(),
        Decision.objects.count(),
    )


@pytest.mark.parametrize(
    ("before", "step"),
    [(nothing, arrival_step), (waiting, decision_step), (accepted, forward_step)],
    ids=["arrival", "decision", "forward"],
)
def test_an_entry_of_a_fact_that_cannot_be_written_cancels_its_step(
    monkeypatch, before, step
):
    make_agent()
    search_tool()
    root = person("root", is_superuser=True)
    call = before(root)
    kept = stored()
    save = AuditEntry.save

    def failing(self, *args, **kwargs):
        if self.reason_code in (SUPERUSER_ONLY_CALL_RIGHT, SUPERUSER_ONLY_DECISION):
            raise DatabaseError("audit entry refused")
        save(self, *args, **kwargs)

    monkeypatch.setattr(AuditEntry, "save", failing)

    with pytest.raises(DatabaseError):
        step(root, call)

    assert stored() == kept
