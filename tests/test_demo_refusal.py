from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest
from arrival_requests import arrival_answer, arrival_body, change_field
from django.conf import settings
from django.core import mail
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from requesters import make_known
from tools import person, search_tool

from reststroke.models import Call
from reststroke.signals import send_call_refused

pytestmark = pytest.mark.django_db

SECRET = "argument-secret-7f3a"


@pytest.fixture
def late_call():
    """Return a waiting call whose deadline has passed, with texts of the agent."""
    make_known(search_tool())
    answer = arrival_answer(
        **arrival_body(
            arguments={"query": SECRET},
            requester_message=SECRET,
            justification=SECRET,
            evidence=SECRET,
        )
    )
    call = Call.objects.get(pk=answer["call"])
    change_field(call, deadline=timezone.now() - timedelta(minutes=1))
    return call


@pytest.fixture
def expire(django_capture_on_commit_callbacks):
    """Run ``expire_calls`` and the receivers of its signal, after the commit."""
    mail.outbox.clear()

    def run():
        with django_capture_on_commit_callbacks(execute=True):
            call_command("expire_calls", stdout=None)

    return run


def test_the_expiry_goes_to_each_decider_with_the_link_and_the_deadline(
    late_call, expire
):
    tool = late_call.tool
    bob = person("bob", tool, email="bob@entreprise.example")
    dave = person("dave", tool, email="dave@entreprise.example")
    person("no-address", tool)
    deadline = late_call.deadline

    expire()

    assert sorted(m.to for m in mail.outbox) == [[bob.email], [dave.email]]
    link = settings.DEMO_SITE_URL + reverse(
        "reststroke_inbox:decision", args=[str(late_call.pk)]
    )
    local = deadline.astimezone(ZoneInfo("Europe/Paris"))
    for message in mail.outbox:
        assert link in message.body
        assert f"{local:%d/%m/%Y à %H:%M}" in message.body
        assert SECRET not in message.subject + message.body


def test_an_expiry_with_no_decider_goes_to_the_demo_recipients(late_call, expire):
    expire()

    assert [m.to for m in mail.outbox] == [list(settings.DEMO_NOTICE_RECIPIENTS)]
    assert str(late_call.pk) in mail.outbox[0].body


def test_with_the_setting_off_the_expiry_sends_no_email(late_call, expire, settings):
    settings.RESTSTROKE_REFUSAL_SIGNAL = False
    person("bob", late_call.tool, email="bob@entreprise.example")

    expire()

    assert mail.outbox == []


def test_a_refusal_that_is_not_the_deadline_sends_no_email(
    late_call, django_capture_on_commit_callbacks
):
    person("bob", late_call.tool, email="bob@entreprise.example")
    mail.outbox.clear()

    with django_capture_on_commit_callbacks(execute=True):
        send_call_refused(late_call, "refused_by_rule")

    assert mail.outbox == []
