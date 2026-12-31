"""The field that asks for the copy of the value, in the inbox and in the admin."""

import re
from datetime import timedelta

import pytest
from arrival_requests import change_field
from django.contrib.messages import get_messages
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext
from django.views.debug import ExceptionReporter, SafeExceptionReporterFilter
from inbox_calls import accepted_by
from inbox_helpers import arrive, url
from requesters import make_known
from tools import allow_decisions, client_of, reviewed_tool, staff

from reststroke.calls.decisions import (
    ALREADY_APPROVED,
    ALREADY_DECIDED,
    DEADLINE_PASSED,
    FINGERPRINT_MISMATCH,
    VALUE_NOT_COPIED,
    decide,
)
from reststroke.calls.precedents import Precedents
from reststroke.models import AuditEntry, Call, Decision
from reststroke.pages.copy_field import CopyField
from reststroke.pages.decision_messages import click_message
from reststroke.pages.decision_view import build_decision_view
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

VALUE = "ann@example.net"
FIELD = 'name="copied_value"'
ADMIN_ACCEPT = "admin:reststroke_call_accept"
PAGES = {
    "inbox": (lambda call: url("decision", call), lambda call: url("accept", call)),
    "admin": (
        lambda call: reverse(ADMIN_ACCEPT, args=[call.pk]),
        lambda call: reverse(ADMIN_ACCEPT, args=[call.pk]),
    ),
}


@pytest.fixture(params=sorted(PAGES))
def accept_url(request):
    return request.param


@pytest.fixture
def tool():
    return reviewed_tool(
        server="docs",
        name="search",
        sends_data_out=True,
        arguments={"to": {"type": "any", "required": False}},
        main_argument="to",
    )


@pytest.fixture
def reader(tool):
    make_known(tool)
    user = staff("reader", ("view_call",))
    allow_decisions(user, tool, 1)
    return user


@pytest.fixture
def call(reader):
    return arrive(arguments={"to": VALUE})


def open_page(client, call, accept_url):
    page = client.get(PAGES[accept_url][0](call))
    assert page.status_code == 200
    return page


def post_accept(client, call, accept_url, **posted):
    page = open_page(client, call, accept_url)
    fingerprint = call.compute_fingerprint()
    assert fingerprint in page.content.decode()
    return client.post(
        PAGES[accept_url][1](call), {"fingerprint": fingerprint, **posted}
    )


def top_messages(response):
    return [str(message) for message in get_messages(response.wsgi_request)]


def test_a_call_with_no_precedent_shows_the_field_and_a_call_with_one_does_not(
    reader, call, accept_url
):
    client = client_of(reader)
    page = open_page(client, call, accept_url).content.decode()
    assert FIELD in page
    assert page.index('name="check_copy"') < page.index(
        'data-reststroke-outcome="accepted"'
    )
    accepted_by(call, reader)
    later = arrive(arguments={"to": VALUE})

    assert FIELD not in open_page(client, later, accept_url).content.decode()


@pytest.mark.parametrize(
    "typed",
    [{"copied_value": "bob@example.net"}, {"copied_value": ""}, {}],
    ids=["wrong", "empty", "missing"],
)
def test_a_wrong_empty_or_missing_copy_brings_the_page_back_with_the_error(
    reader, call, accept_url, typed
):
    response = post_accept(client_of(reader), call, accept_url, **typed)

    page = response.content.decode()
    assert response.status_code == 200
    assert gettext("This is not the value of the call.") in page
    assert 'aria-invalid="true"' in page
    assert "autofocus" in page
    assert f'value="{typed.get("copied_value", "")}"' in page
    [line] = top_messages(response)
    assert line.startswith(click_message(VALUE_NOT_COPIED))
    assert 'href="#reststroke-copied-value"' in line
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    stored = str(list(AuditEntry.objects.filter(call=call).values()))
    assert VALUE_NOT_COPIED in stored
    assert "bob@example.net" not in stored


@pytest.mark.parametrize("typed", [VALUE, f"  {VALUE}\r\n"], ids=["exact", "padded"])
def test_the_exact_value_accepts_the_call(reader, call, accept_url, typed):
    response = post_accept(client_of(reader), call, accept_url, copied_value=typed)

    assert response.status_code == 302
    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED


def test_the_key_enter_checks_the_copy_and_never_accepts(reader, call, accept_url):
    client = client_of(reader)
    wrong = post_accept(
        client, call, accept_url, check_copy="1", copied_value="bob@example.net"
    )
    right = post_accept(client, call, accept_url, check_copy="1", copied_value=VALUE)

    assert gettext("This is not the value of the call.") in wrong.content.decode()
    page = right.content.decode()
    assert right.status_code == 200
    assert gettext("This is not the value of the call.") not in page
    assert f'value="{VALUE}"' in page
    assert 'data-reststroke-outcome="accepted" aria-describedby' in page
    assert re.findall(r"<[^>]* autofocus[^>]*>", page) == [
        re.search(r'<input[^>]*name="copied_value"[^>]*>', page).group()
    ]
    assert 'aria-describedby="reststroke-copied-value_right"' in page
    assert 'id="reststroke-copied-value_right"' in page
    assert gettext("This is the value of the call. “Accept” sends your answer.") in page
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    assert not AuditEntry.objects.filter(call=call, reason_code=VALUE_NOT_COPIED)


def test_a_check_without_an_answer_says_so_and_does_not_call_the_value_wrong(
    reader, call, accept_url, monkeypatch
):
    monkeypatch.setattr(Precedents, "has_precedent", lambda self: {})

    response = post_accept(client_of(reader), call, accept_url, copied_value=VALUE)

    page = response.content.decode()
    assert response.status_code == 200
    assert gettext("The value could not be checked: try again.") in page
    assert gettext("This is not the value of the call.") not in page
    assert Call.objects.get(pk=call.pk).status == CallStatus.PENDING


def test_the_typed_text_is_hidden_from_the_error_report_of_a_crash(
    reader, call, accept_url, monkeypatch
):
    def crash(*args, **kwargs):
        raise RuntimeError("the step failed")

    monkeypatch.setattr(Call, "move_to", crash)
    client = client_of(reader, raise_request_exception=False)

    response = post_accept(client, call, accept_url, copied_value=VALUE)

    posted = SafeExceptionReporterFilter().get_post_parameters(response.wsgi_request)
    assert response.status_code == 500
    assert VALUE not in str(dict(posted))


def change_it(call, reader):
    Call.objects.filter(pk=call.pk).update(requester_message="changed")


def expire_it(call, reader):
    change_field(call, deadline=timezone.now() - timedelta(hours=1))


def decide_it(call, reader):
    decide(
        call,
        reader,
        Decision.Outcome.REFUSED,
        "no",
        fingerprint=call.compute_fingerprint(),
        reason_code="other",
    )


def approve_it(call, reader):
    Call.objects.filter(pk=call.pk).update(approvals_needed=2)
    call.refresh_from_db()
    accepted_by(call, reader)


@pytest.mark.parametrize(
    ("meanwhile", "code"),
    [
        (change_it, FINGERPRINT_MISMATCH),
        (expire_it, DEADLINE_PASSED),
        (decide_it, ALREADY_DECIDED),
        (approve_it, ALREADY_APPROVED),
    ],
    ids=["changed", "expired", "decided", "approved-by-this-person"],
)
def test_a_check_of_the_copy_on_a_call_that_cannot_be_accepted_says_why(
    reader, call, accept_url, meanwhile, code
):
    client = client_of(reader)
    open_page(client, call, accept_url)
    meanwhile(call, reader)

    response = client.post(
        PAGES[accept_url][1](call), {"check_copy": "1", "copied_value": VALUE}
    )

    assert response.status_code == 302
    assert top_messages(response) == [click_message(code)]


TYPED = "typed-by-the-person-9137"


@pytest.mark.parametrize("crash_in", ["check", "page"])
def test_the_typed_text_is_out_of_the_html_error_report_of_a_crash_in_the_page(
    reader, call, accept_url, monkeypatch, crash_in
):
    def crash(*args, **kwargs):
        raise RuntimeError("the page failed")

    if crash_in == "check":
        monkeypatch.setattr(Precedents, "has_precedent", crash)
    else:
        monkeypatch.setattr(CopyField, "error_text", property(crash))
    client = client_of(reader, raise_request_exception=False)
    fingerprint = call.compute_fingerprint()

    response = client.post(
        PAGES[accept_url][1](call),
        {"fingerprint": fingerprint, "check_copy": "1", "copied_value": TYPED},
    )

    assert response.status_code == 500
    report = ExceptionReporter(
        response.wsgi_request, *response.exc_info, is_email=False
    ).get_traceback_html()
    assert "the page failed" in report
    assert TYPED not in report


def test_the_view_of_a_closed_call_makes_no_query_of_the_precedents(
    reader, call, monkeypatch
):
    decide_it(call, reader)
    call.refresh_from_db()

    def forbidden(*args, **kwargs):
        raise AssertionError("the precedents were made")

    monkeypatch.setattr(Precedents, "__init__", forbidden)

    assert not build_decision_view(call, reader).value_to_copy.asked


CHANGED = "The content of this call changed while you were reading. Read it again "


@pytest.mark.parametrize(
    ("page", "notice"),
    [
        (
            "inbox",
            CHANGED + "before you decide: the reason that you typed to refuse is kept.",
        ),
        ("admin", CHANGED + "before you decide."),
    ],
)
def test_the_notice_of_a_changed_content_says_only_what_the_page_keeps(
    reader, call, page, notice
):
    client = client_of(reader)
    state_url = open_page(client, call, page).context["state_url"]
    change_it(call, reader)

    assert client.get(state_url).json()["notice"] == gettext(notice)
