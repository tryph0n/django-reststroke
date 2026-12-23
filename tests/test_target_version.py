import logging

import pytest
from arrival_requests import arrival_answer, get_answer, post_arrival, post_forward
from django.contrib.auth import get_user_model
from django.db import connection
from requesters import make_known
from tools import person, reviewed_tool

from reststroke.calls.decisions import decide
from reststroke.models import Call, Decision
from reststroke.rights import TARGET_CHANGED
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

DECLARATION = {
    "record": {"type": "string", "target": True, "required": False},
    "other": {"type": "string", "target": True, "required": False},
}
VERSIONS = {"a": "1", "b": "1"}
READS = []
FAILURE = []


SEES = {"a": True, "b": True, "hidden": False}


def sees_known(user, target):
    return SEES.get(target)


def version_of(target):
    READS.append(target)
    if FAILURE == ["raise"]:
        raise ValueError("the record is gone")
    if FAILURE == ["database"]:
        with connection.cursor() as cursor:
            cursor.execute("select * from a_table_that_does_not_exist")
    if FAILURE == ["not a text"]:
        return 7
    return VERSIONS[target]


@pytest.fixture(autouse=True)
def host(settings):
    VERSIONS.update({"a": "1", "b": "1"})
    READS.clear()
    FAILURE.clear()
    SEES.update({"a": True, "b": True, "hidden": False})
    settings.RESTSTROKE_TARGET_VISIBILITY = {"docs/read": f"{__name__}.sees_known"}
    settings.RESTSTROKE_TARGET_VERSION = {"docs/read": f"{__name__}.version_of"}


@pytest.fixture
def read():
    tool = reviewed_tool(
        server="docs", name="read", sends_data_out=False, arguments=DECLARATION
    )
    make_known(tool)
    person("decider", tool)
    return tool


def accepted_call(gate, **arguments):
    call = Call.objects.get(
        pk=arrival_answer(gate, tool="read", arguments=arguments)["call"]
    )
    decide(
        call,
        person_named("decider"),
        Decision.Outcome.ACCEPTED,
        fingerprint=call.fingerprint,
    )
    return Call.objects.get(pk=call.pk)


def person_named(name):
    return get_user_model().objects.get_by_natural_key(name)


def forward_answer(gate, call):
    response = post_forward(call.pk, gate)
    assert response.status_code == 200
    call.refresh_from_db()
    return response.json()


def test_a_changed_target_refuses_the_forward_and_an_unchanged_one_passes(gate, read):
    changed = accepted_call(gate, record="a", other="b")
    unchanged = accepted_call(gate, record="a", other="b")
    assert changed.target_versions == {"record": "1", "other": "1"}

    VERSIONS["b"] = "2"
    body = forward_answer(gate, changed)

    assert body == {"call": str(changed.pk), "answer": "no", "reason": TARGET_CHANGED}
    assert changed.status == CallStatus.REFUSED
    assert changed.audit_entries.order_by("pk").last().reason_code == TARGET_CHANGED
    assert changed.decisions.count() == 1
    assert get_answer(changed.pk, gate).json()["reason"] == TARGET_CHANGED

    VERSIONS["b"] = "1"
    assert forward_answer(gate, unchanged)["answer"] == "yes"
    assert unchanged.status == CallStatus.FORWARDED


@pytest.mark.parametrize(
    ("failure", "error_type"),
    [
        ("raise", "ValueError"),
        ("database", "ProgrammingError"),
        ("not a text", "TypeError"),
    ],
)
def test_a_version_function_that_fails_at_the_forward_refuses_the_call(
    gate, read, caplog, failure, error_type
):
    call = accepted_call(gate, record="a")
    FAILURE.append(failure)
    caplog.set_level(logging.WARNING, logger="reststroke.rights")

    body = forward_answer(gate, call)

    assert body == {"call": str(call.pk), "answer": "no", "reason": TARGET_CHANGED}
    assert call.status == CallStatus.REFUSED
    (line,) = [
        r for r in caplog.records if r.reststroke_event == "target_version_unreadable"
    ]
    assert (line.reststroke_tool, line.reststroke_error_type) == (
        "docs/read",
        error_type,
    )


def test_a_target_with_no_stored_version_refuses_the_forward(
    gate, read, settings, caplog
):
    settings.RESTSTROKE_TARGET_VERSION = {}
    call = accepted_call(gate, record="a")
    assert call.target_versions == {}
    settings.RESTSTROKE_TARGET_VERSION = {"docs/read": f"{__name__}.version_of"}
    caplog.set_level(logging.WARNING, logger="reststroke.rights")

    body = forward_answer(gate, call)

    assert body == {"call": str(call.pk), "answer": "no", "reason": TARGET_CHANGED}
    assert call.status == CallStatus.REFUSED
    (line,) = [
        r for r in caplog.records if r.reststroke_event == "target_version_unreadable"
    ]
    assert line.reststroke_error_type == "MissingVersion"


@pytest.mark.parametrize("failure", ["raise", "not a text"])
def test_an_error_of_the_version_function_at_the_arrival_stores_nothing(
    gate, read, failure
):
    FAILURE.append(failure)
    gate.raise_request_exception = False

    response = post_arrival(gate, tool="read", arguments={"record": "a"})

    assert response.status_code == 500
    assert not Call.objects.exists()


def test_the_version_function_does_not_run_for_a_target_that_is_not_visible(gate, read):
    refused = post_arrival(gate, tool="read", arguments={"record": "hidden"})
    assert refused.status_code == 201
    assert READS == []

    call = accepted_call(gate, record="a")
    SEES["a"] = False
    READS.clear()
    body = forward_answer(gate, call)

    assert body["reason"] == "target_not_visible"
    assert READS == []


def test_a_call_with_no_target_or_a_tool_not_named_reads_no_version(
    gate, read, settings
):
    no_target = accepted_call(gate)
    assert forward_answer(gate, no_target)["answer"] == "yes"
    settings.RESTSTROKE_TARGET_VERSION = {}
    unnamed = accepted_call(gate, record="a")

    assert forward_answer(gate, unnamed)["answer"] == "yes"
    assert READS == []
    assert no_target.target_versions == unnamed.target_versions == {}
