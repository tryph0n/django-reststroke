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

pytestmark = pytest.mark.django_db

SECRET = "argument-secret-7f3a"


@pytest.fixture
def waiting_call():
    """Return a waiting call whose reminder time has come, on the demo setting."""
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
    now = timezone.now()
    change_field(
        call,
        created_at=now - timedelta(seconds=600),
        deadline=now + timedelta(seconds=400),
    )
    return call


@pytest.fixture
def remind(django_capture_on_commit_callbacks):
    """Run ``expire_calls`` and the receivers of its reminder, after the commit."""
    mail.outbox.clear()

    def run():
        with django_capture_on_commit_callbacks(execute=True):
            call_command("expire_calls", stdout=None)

    return run


def test_the_reminder_goes_to_each_decider_with_the_link_and_the_deadline(
    waiting_call, remind
):
    tool = waiting_call.tool
    bob = person("bob", tool, email="bob@entreprise.example")
    dave = person("dave", tool, email="dave@entreprise.example")
    person("no-address", tool)

    remind()

    assert sorted(m.to for m in mail.outbox) == [[bob.email], [dave.email]]
    link = settings.DEMO_SITE_URL + reverse(
        "reststroke_inbox:decision", args=[str(waiting_call.pk)]
    )
    local = waiting_call.deadline.astimezone(ZoneInfo("Europe/Paris"))
    for message in mail.outbox:
        assert message.subject.startswith("Rappel")
        assert link in message.body
        assert f"{local:%d/%m/%Y à %H:%M}" in message.body
        assert SECRET not in message.subject + message.body


def test_a_reminder_with_no_decider_goes_to_the_demo_recipients(waiting_call, remind):
    remind()

    assert [m.to for m in mail.outbox] == [list(settings.DEMO_NOTICE_RECIPIENTS)]
    assert str(waiting_call.pk) in mail.outbox[0].body
    assert SECRET not in mail.outbox[0].body


def test_a_second_run_sends_no_second_reminder_email(waiting_call, remind):
    person("bob", waiting_call.tool, email="bob@entreprise.example")
    remind()
    mail.outbox.clear()

    remind()

    assert mail.outbox == []
