import datetime
import json

import pytest
from admin_decisions_helpers import (
    accept_url,
    arrive,
    change_url,
    client_of,
    page_fingerprint,
    refuse_url,
)
from django.utils.html import escape

from reststroke.models import Call
from reststroke.statuses import CallStatus
from reststroke.utils.depth import MAX_DEPTH

pytestmark = pytest.mark.django_db


def test_a_call_at_the_deepest_allowed_nesting_shows_its_arguments(known, decider):
    deepest = "x"
    for _ in range(MAX_DEPTH - 1):
        deepest = [deepest]
    call = arrive(known, arguments={"query": deepest})

    response = client_of(decider).get(accept_url(call))

    assert response.status_code == 200
    assert response.content.decode().count("[") >= MAX_DEPTH - 1


def test_the_buttons_show_only_to_a_person_who_can_decide_a_waiting_call(
    call, decider, viewer
):
    page = client_of(decider).get(change_url(call)).content.decode()
    assert accept_url(call) in page
    assert refuse_url(call) in page
    page = client_of(viewer).get(change_url(call)).content.decode()
    assert accept_url(call) not in page
    assert refuse_url(call) not in page
    Call.objects.filter(pk=call.pk).update(status=CallStatus.REFUSED)
    page = client_of(decider).get(change_url(call)).content.decode()
    assert accept_url(call) not in page
    assert refuse_url(call) not in page


def test_the_page_shows_each_field_of_the_fingerprint(known, decider):
    arguments = {"b": "é", "aa": {"z": 1, "yy": [1, 2]}}
    call = arrive(
        known,
        arguments=arguments,
        requester_message="message-4c1d",
        justification="justification-9e2b",
        evidence="evidence-5a7f",
    )
    Call.objects.filter(pk=call.pk).update(
        deadline=datetime.datetime(2036, 3, 14, 22, 30, tzinfo=datetime.UTC)
    )
    call.refresh_from_db()
    Call.objects.filter(pk=call.pk).update(fingerprint=call.compute_fingerprint())
    exact = escape(json.dumps(arguments, ensure_ascii=False, indent=2, sort_keys=True))
    for url in (accept_url(call), refuse_url(call)):
        response = client_of(decider).get(url)
        assert response.status_code == 200
        page = response.content.decode()
        for text in (
            "docs",
            "search",
            "requester",
            "justification-9e2b",
            "evidence-5a7f",
            "14 mars 2036 23:30",
        ):
            assert f"<td>{text}</td>" in page
        assert f"<pre>{exact}</pre>" in page
        assert '<p class="reststroke-message">message-4c1d</p>' in page
        assert "<td>message-4c1d</td>" not in page
        assert page_fingerprint(response) == call.compute_fingerprint()
        assert ('name="reason"' in page) is (url == refuse_url(call))


def test_the_page_escapes_what_the_agent_wrote(known, decider):
    call = arrive(
        known,
        arguments={"q": "<script>alert(1)</script>"},
        justification="<b>x</b>",
        evidence="<img src=x>",
    )
    page = client_of(decider).get(refuse_url(call)).content.decode()
    for raw in ("<script>alert(1)</script>", "<b>x</b>", "<img src=x>"):
        assert raw not in page
        assert escape(raw) in page
