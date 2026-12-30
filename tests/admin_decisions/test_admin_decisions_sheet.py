import re

import pytest
from admin_decisions_helpers import accept_url, change_url, refuse_url
from django.urls import reverse
from django.utils.html import strip_tags
from inbox_calls import accepted_by, expired_after_an_acceptance
from tools import client_of

pytestmark = pytest.mark.django_db

SHEET = re.compile(r'<article class="reststroke-slip.*?</article>', re.DOTALL)
BUTTONS = re.compile(
    r'<(?:div class="reststroke-two|form class="reststroke-reasons).*?</li>', re.DOTALL
)


def sheet_of(client, url):
    """Return the words of the sheet of a call, without its buttons."""
    [sheet] = SHEET.findall(client.get(url).content.decode())
    return strip_tags(BUTTONS.sub("", sheet)).split()


def test_the_admin_and_the_inbox_show_one_sheet_before_and_after_the_decision(
    decider, call
):
    client = client_of(decider)
    inbox = reverse("reststroke_inbox:decision", args=[call.pk])

    waiting = sheet_of(client, change_url(call))
    for page in (inbox, accept_url(call), refuse_url(call)):
        assert sheet_of(client, page) == waiting

    accepted_by(call, decider)

    accepted = sheet_of(client, change_url(call))
    assert accepted == sheet_of(client, inbox)
    assert accepted != waiting


def test_a_person_who_may_only_view_a_call_reads_its_fields_and_no_sheet(
    decider, viewer, known, tool
):
    # The step of the decision comes from an audit entry, which a viewer may not read.
    call = expired_after_an_acceptance(known, tool, decider)

    deciding = client_of(decider).get(change_url(call)).content.decode()
    viewing = client_of(viewer).get(change_url(call)).content.decode()

    assert SHEET.search(deciding)
    assert not SHEET.search(viewing)
    assert str(call) in strip_tags(viewing)
