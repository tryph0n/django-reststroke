import threading
from datetime import timedelta
from io import StringIO
from types import SimpleNamespace

import pytest
from arrival_requests import arrival_answer, post_forward
from django.core.management import call_command
from django.db import DatabaseError
from django.urls import reverse
from gate_keys import gate_client
from race_threads import start_threads
from requesters import make_known
from rules import rule_in_force
from tools import person, search_tool

from reststroke.calls import outcomes
from reststroke.calls.decisions import decide
from reststroke.models import AuditEntry, Call, Decision, Rule
from reststroke.statuses import CallStatus
from reststroke.utils import strict_json

pytestmark = pytest.mark.django_db

NOT_OPEN = {"error": "outcome_not_open"}


@pytest.fixture
def tool():
    tool = search_tool()
    make_known(tool)
    return tool


def arrive(gate):
    return Call.objects.get(pk=arrival_answer(gate)["call"])


def forwarded(gate, tool):
    if not Rule.objects.exists():
        rule_in_force(tool, Rule.Effect.ACCEPT)
    call = arrive(gate)
    response = post_forward(call.pk, gate)
    assert response.json()["answer"] == "yes"
    return Call.objects.get(pk=call.pk)


def report(gate, call_id, outcome):
    return gate.post(
        reverse("reststroke:outcome", args=[call_id]),
        {"outcome": outcome},
        content_type="application/json",
    )


def run_pass():
    out = StringIO()
    call_command("expire_calls", stdout=out)
    return out.getvalue()


def test_the_reported_outcome_of_a_forwarded_call_is_stored_once(gate, tool):
    call = forwarded(gate, tool)
    entries = call.audit_entries.count()

    response = report(gate, call.pk, "succeeded")

    assert response.status_code == 200
    assert response["Content-Type"] == "application/json"
    assert response.json() == {"call": str(call.pk), "outcome": "succeeded"}
    again = report(gate, call.pk, "failed")
    assert again.status_code == 409
    assert again.json() == NOT_OPEN
    call.refresh_from_db()
    assert (call.status, call.outcome) == (CallStatus.FORWARDED, "succeeded")
    assert call.audit_entries.count() == entries + 1


@pytest.mark.parametrize("outcome", ["succeeded", "failed"])
def test_a_reported_outcome_writes_one_entry_that_names_it(gate, tool, outcome):
    call = forwarded(gate, tool)
    forward = call.audit_entries.get(old_status=CallStatus.ACCEPTED)

    assert report(gate, call.pk, outcome).status_code == 200

    entry = call.audit_entries.get(reason_code=f"outcome_{outcome}")
    assert (entry.old_status, entry.new_status) == ("forwarded", "forwarded")
    assert entry.actor is None
    assert entry.fingerprint == forward.fingerprint


def test_an_audit_entry_that_cannot_be_written_cancels_the_reported_outcome(
    gate, tool, monkeypatch
):
    call = forwarded(gate, tool)
    entries = call.audit_entries.count()

    def failing(self, *args, **kwargs):
        raise DatabaseError("audit entry refused")

    monkeypatch.setattr(AuditEntry, "save", failing)
    with pytest.raises(DatabaseError):
        report(gate, call.pk, "succeeded")
    monkeypatch.undo()

    call.refresh_from_db()
    assert call.outcome == ""
    assert call.audit_entries.count() == entries
    assert report(gate, call.pk, "succeeded").status_code == 200


def test_an_audit_entry_that_cannot_be_written_cancels_the_unknown_outcomes(
    gate, tool, settings, monkeypatch
):
    settings.RESTSTROKE_OUTCOME_SECONDS = 0
    call = forwarded(gate, tool)
    entries = call.audit_entries.count()

    def failing(self, *args, **kwargs):
        raise DatabaseError("audit entry refused")

    monkeypatch.setattr(AuditEntry, "save", failing)
    with pytest.raises(DatabaseError):
        outcomes.give_unknown_outcomes()
    monkeypatch.undo()

    call.refresh_from_db()
    assert call.outcome == ""
    assert call.audit_entries.count() == entries
    assert outcomes.give_unknown_outcomes() == 1


@pytest.mark.parametrize("decision", [Decision.Outcome.ACCEPTED])
def test_a_call_that_is_not_forwarded_takes_no_outcome(gate, tool, decision):
    decider = person("decider", tool)
    call = arrive(gate)
    decide(call, decider, decision, fingerprint=call.fingerprint)
    call.refresh_from_db()
    status = call.status

    response = report(gate, call.pk, "succeeded")

    assert response.status_code == 409
    assert response.json() == NOT_OPEN
    call.refresh_from_db()
    assert (call.status, call.outcome) == (status, "")


def later(monkeypatch, when):
    monkeypatch.setattr(outcomes, "timezone", SimpleNamespace(now=lambda: when))


@pytest.mark.parametrize("seconds", [None, 60])
def test_a_forwarded_call_with_no_report_within_the_delay_gets_unknown(
    gate, tool, settings, monkeypatch, seconds
):
    if seconds is not None:
        settings.RESTSTROKE_OUTCOME_SECONDS = seconds
    delay = timedelta(seconds=seconds or 60 * 60)
    late = forwarded(gate, tool)
    on_time = forwarded(gate, tool)
    forwarded_at = late.audit_entries.get(new_status=CallStatus.FORWARDED).created_at
    later(monkeypatch, forwarded_at + delay)

    assert report(gate, late.pk, "succeeded").json() == NOT_OPEN
    assert run_pass() == "Expired calls: 0, unknown outcomes: 1, reminders: 0\n"

    late.refresh_from_db()
    on_time.refresh_from_db()
    assert (late.status, late.outcome) == (CallStatus.FORWARDED, "unknown")
    assert on_time.outcome == ""
    entry = late.audit_entries.get(reason_code="outcome_unknown")
    assert (entry.old_status, entry.new_status) == ("forwarded", "forwarded")
    assert not on_time.audit_entries.filter(reason_code="outcome_unknown").exists()
    assert report(gate, late.pk, "failed").json() == NOT_OPEN
    assert report(gate, on_time.pk, "failed").status_code == 200
    assert run_pass() == "Expired calls: 0, unknown outcomes: 0, reminders: 0\n"
    late.refresh_from_db()
    on_time.refresh_from_db()
    assert (late.outcome, on_time.outcome) == ("unknown", "failed")
    assert late.audit_entries.filter(reason_code="outcome_unknown").count() == 1


REFUSED_REPORTS = {
    "text-plain": ("text/plain", "succeeded", 415, {"error": "unsupported_media_type"}),
    "not-json": ("application/json", "{not json", 400, {"error": "invalid_json"}),
    "a-list": ("application/json", "[]", 400, {"error": "invalid_json"}),
    "no-outcome": (
        "application/json",
        "{}",
        422,
        {"error": "invalid_field", "field": "outcome"},
    ),
    "unknown-from-the-gate": (
        "application/json",
        '{"outcome": "unknown"}',
        422,
        {"error": "invalid_field", "field": "outcome"},
    ),
}


@pytest.mark.parametrize("case", REFUSED_REPORTS)
def test_a_bad_report_is_refused_and_stores_nothing(gate, tool, case):
    content_type, body, status, error = REFUSED_REPORTS[case]
    call = forwarded(gate, tool)

    response = gate.post(
        reverse("reststroke:outcome", args=[call.pk]), body, content_type=content_type
    )

    assert response.status_code == status
    assert response.json() == error
    call.refresh_from_db()
    assert call.outcome == ""


def test_a_report_that_the_parser_cannot_nest_is_invalid_json_and_changes_nothing(
    gate, tool, monkeypatch
):
    call = forwarded(gate, tool)

    def too_deep(*args, **kwargs):
        raise RecursionError

    monkeypatch.setattr(strict_json, "json", SimpleNamespace(loads=too_deep))

    response = gate.post(
        reverse("reststroke:outcome", args=[call.pk]),
        '{"outcome": [[]]}',
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.json() == {"error": "invalid_json"}
    assert Call.objects.get(pk=call.pk).outcome == ""


def test_a_very_deep_report_is_refused_and_changes_nothing(gate, tool):
    call = forwarded(gate, tool)
    depth = 100_000

    response = gate.post(
        reverse("reststroke:outcome", args=[call.pk]),
        '{"outcome": ' + "[" * depth + "]" * depth + "}",
        content_type="application/json",
    )

    assert (response.status_code, response.json()["error"]) in {
        (400, "invalid_json"),
        (422, "invalid_field"),
    }
    assert Call.objects.get(pk=call.pk).outcome == ""


@pytest.mark.parametrize("identifier", ["next", "abc"])
def test_a_report_on_an_unknown_call_is_refused(gate, tool, identifier):
    call = forwarded(gate, tool)
    if identifier == "next":
        identifier = str(call.pk + 1)

    response = report(gate, identifier, "succeeded")

    assert response.status_code == 404
    assert response.json() == {"error": "unknown_call"}
    call.refresh_from_db()
    assert call.outcome == ""


@pytest.mark.django_db(transaction=True)
def test_a_report_that_holds_the_call_is_not_overwritten_by_the_pass(
    tool, settings, monkeypatch
):
    call = forwarded(gate_client(enforce_csrf_checks=True), tool)
    checked = threading.Event()
    go_on = threading.Event()
    released = []
    original = outcomes._end_of_reports

    def check_then_wait(now):
        result = original(now)
        if threading.current_thread() is not threading.main_thread():
            checked.set()
            released.append(go_on.wait(timeout=5))
        return result

    monkeypatch.setattr(outcomes, "_end_of_reports", check_then_wait)

    def run():
        return report(gate_client(enforce_csrf_checks=True), call.pk, "failed")

    workers = start_threads(run)
    assert checked.wait(timeout=5)
    settings.RESTSTROKE_OUTCOME_SECONDS = 0
    unknown_while_held = run_pass()
    go_on.set()
    responses = workers.join()

    assert released == [True]
    assert unknown_while_held == "Expired calls: 0, unknown outcomes: 0, reminders: 0\n"
    assert responses[0].status_code == 200
    call.refresh_from_db()
    assert call.outcome == "failed"
    assert run_pass() == "Expired calls: 0, unknown outcomes: 0, reminders: 0\n"
