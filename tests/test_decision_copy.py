"""The copy of the main argument that decide() asks to accept a call with no precedent."""

from datetime import timedelta

import pytest
from arrival_requests import change_field
from django.utils import timezone
from django.views.debug import ExceptionReporter
from inbox_calls import copy_to_type
from inbox_helpers import arrive
from requesters import make_known
from tools import allow_decisions, person, reviewed_tool

from reststroke.calls.decisions import (
    ALREADY_DECIDED,
    FINGERPRINT_MISMATCH,
    VALUE_NOT_COPIED,
    DecisionRefused,
    decide,
)
from reststroke.calls.precedents import Precedents
from reststroke.models import Call, Decision
from reststroke.statuses import CallStatus
from reststroke.utils.codes import DEADLINE_PASSED

pytestmark = pytest.mark.django_db

ACCEPTED = Decision.Outcome.ACCEPTED
DECLARED = {
    "to": {"type": "any", "required": False},
    "invoice": {"type": "string", "required": False, "target": True},
}


@pytest.fixture
def tool():
    return reviewed_tool(
        server="docs",
        name="search",
        sends_data_out=True,
        arguments=DECLARED,
        main_argument="to",
    )


@pytest.fixture
def reader(tool):
    make_known(tool)
    user = person("reader")
    allow_decisions(user, tool, 1)
    return user


def accept(call, user, copied_value=None):
    return decide(
        call,
        user,
        ACCEPTED,
        fingerprint=call.compute_fingerprint(),
        copied_value=copied_value,
    )


def waiting(**arguments):
    return arrive(arguments=arguments)


@pytest.mark.parametrize(
    ("value", "asked"),
    [
        ("ann@example.net", "ann@example.net"),
        ("  ann@example.net \n", "ann@example.net"),
        ("a" * 300, "a" * 300),
        (12, "12"),
        (None, "null"),
        (False, "false"),
        ("ann\u200b", "ann\\u200b"),
        ("ann\u00a0", "ann\\u00a0"),
        ("", None),
        ("   \n ", None),
        ("one\ntwo", None),
        ("ann\n\n", "ann"),
        (["ann"], None),
        ({"to": "ann"}, None),
    ],
    ids=[
        "plain",
        "spaces-and-break-at-the-ends",
        "long-line",
        "number",
        "null",
        "boolean",
        "hidden-character-is-an-escape",
        "no-break-space-is-not-a-space-here",
        "empty",
        "only-spaces",
        "several-lines",
        "break-after-the-text-still-asks",
        "list",
        "object",
    ],
)
def test_the_text_to_copy_for_each_kind_of_value(reader, value, asked):
    call = waiting(to="x")
    change_field(call, arguments={"to": value})

    assert copy_to_type(reader, call) == asked


@pytest.mark.parametrize(
    "typed",
    ["ann@example.net", "  ann@example.net\n", "ann@example.net\r\n"],
    ids=["exact", "spaces-and-line-feed", "line-break-of-a-form"],
)
def test_the_exact_value_and_the_value_with_spaces_around_it_accept(reader, typed):
    call = waiting(to="ann@example.net")

    accept(call, reader, typed)

    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED


@pytest.mark.parametrize(
    "typed",
    ["", "ann@example.org", "Ann@example.net", None],
    ids=["empty", "wrong", "capital", "missing"],
)
def test_an_empty_a_wrong_and_a_missing_copy_leave_the_call_waiting(reader, typed):
    call = waiting(to="ann@example.net")

    with pytest.raises(DecisionRefused) as refused:
        accept(call, reader, typed)

    call.refresh_from_db()
    assert refused.value.reason_code == VALUE_NOT_COPIED
    assert call.status == CallStatus.PENDING
    assert not call.decisions.exists()
    entries = call.audit_entries.filter(reason_code=VALUE_NOT_COPIED)
    assert [(e.actor, e.person) for e in entries] == [(reader, None)]


def test_the_text_typed_is_in_no_audit_entry_and_no_error(reader):
    call = waiting(to="ann@example.net")
    typed = "secret-from-the-clipboard"

    with pytest.raises(DecisionRefused) as refused:
        accept(call, reader, typed)

    stored = [
        str(value)
        for entry in call.audit_entries.all()
        for value in vars(entry).values()
    ]
    assert typed not in " ".join(stored)
    assert typed not in repr(refused.value)


def test_a_refusal_asks_for_no_copy(reader):
    call = waiting(to="ann@example.net")

    decide(
        call,
        reader,
        Decision.Outcome.REFUSED,
        fingerprint=call.compute_fingerprint(),
        reason_code="not_requested",
    )

    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED


def test_a_value_with_a_precedent_asks_for_no_copy(reader):
    accept(waiting(to="ann@example.net"), reader, "ann@example.net")
    later = waiting(to="ann@example.net")

    accept(later, reader)

    later.refresh_from_db()
    assert later.status == CallStatus.ACCEPTED


def test_the_only_precedent_that_goes_after_the_page_is_shown_refuses_the_click(
    reader,
):
    earlier = waiting(to="ann@example.net")
    accept(earlier, reader, "ann@example.net")
    call = waiting(to="ann@example.net")
    assert copy_to_type(reader, call) is None
    Call.objects.filter(pk=earlier.pk).update(content_emptied_at=timezone.now())

    with pytest.raises(DecisionRefused) as refused:
        accept(call, reader)

    assert refused.value.reason_code == VALUE_NOT_COPIED


def sees_each_record(user, value):
    return True


def test_a_target_as_main_argument_asks_for_no_copy(reader, tool, settings):
    settings.RESTSTROKE_TARGET_VISIBILITY = {
        "docs/search": f"{__name__}.sees_each_record"
    }
    tool.main_argument = "invoice"
    tool.reviewed_fingerprint = tool.definition_fingerprint()
    tool.save()
    call = waiting(invoice="F-1")

    accept(call, reader)

    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED


def change_it(call):
    posted = call.compute_fingerprint()
    Call.objects.filter(pk=call.pk).update(requester_message="changed")
    return posted


def expire_it(call):
    change_field(call, deadline=timezone.now() - timedelta(hours=1))
    return call.compute_fingerprint()


def decide_it(call):
    posted = call.compute_fingerprint()
    accept(call, person("other", call.tool), "ann@example.net")
    return posted


@pytest.mark.parametrize(
    ("meanwhile", "code"),
    [
        (change_it, FINGERPRINT_MISMATCH),
        (expire_it, DEADLINE_PASSED),
        (decide_it, ALREADY_DECIDED),
    ],
    ids=["changed", "expired", "decided"],
)
def test_a_call_that_changed_expired_or_was_decided_gets_its_own_reason_not_the_copy(
    reader, meanwhile, code
):
    call = waiting(to="ann@example.net")
    posted = meanwhile(call)

    with pytest.raises(DecisionRefused) as refused:
        decide(call, reader, ACCEPTED, fingerprint=posted)

    assert refused.value.reason_code == code


def test_a_call_that_the_query_gave_no_answer_for_is_refused_with_the_right_copy(
    reader, monkeypatch
):
    call = waiting(to="ann@example.net")
    monkeypatch.setattr(Precedents, "has_precedent", lambda self: {})

    with pytest.raises(DecisionRefused) as refused:
        accept(call, reader, "ann@example.net")

    call.refresh_from_db()
    assert refused.value.reason_code == VALUE_NOT_COPIED
    assert call.status == CallStatus.PENDING


def crash(*args, **kwargs):
    raise RuntimeError("the step failed")


@pytest.mark.parametrize(
    ("outcome", "step", "secret"),
    [
        (ACCEPTED, (Precedents, "has_precedent"), "secret-from-the-clipboard"),
        (Decision.Outcome.REFUSED, (Call, "move_to"), "secret-details-of-a-refusal"),
    ],
    ids=["copied-value", "details-of-a-refusal"],
)
def test_a_crash_inside_decide_does_not_show_the_text_of_the_person_in_the_report(
    reader, monkeypatch, outcome, step, secret
):
    call = waiting(to="ann@example.net")
    monkeypatch.setattr(*step, crash)
    given = (
        {"copied_value": secret}
        if outcome == ACCEPTED
        else {"reason": secret, "reason_code": "other"}
    )

    with pytest.raises(RuntimeError) as crashed:
        decide(call, reader, outcome, fingerprint=call.compute_fingerprint(), **given)

    report = ExceptionReporter(
        None, crashed.type, crashed.value, crashed.tb
    ).get_traceback_text()
    assert "the step failed" in report
    assert secret not in report


def test_each_of_two_approvers_copies_the_value(tool, reader):
    other = person("other", tool)
    call = waiting(to="ann@example.net")
    Call.objects.filter(pk=call.pk).update(approvals_needed=2)
    call.refresh_from_db()

    accept(call, reader, "ann@example.net")
    with pytest.raises(DecisionRefused) as refused:
        accept(call, other)
    accept(call, other, "ann@example.net")

    call.refresh_from_db()
    assert refused.value.reason_code == VALUE_NOT_COPIED
    assert call.status == CallStatus.ACCEPTED
