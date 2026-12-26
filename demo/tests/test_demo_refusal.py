from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest
from demo_arrivals import change_field, make_waiting_call
from demo_users import person
from django.conf import settings
from django.core import mail
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone, translation

from reststroke.models import NotificationChoice
from reststroke.signals import send_call_refused

pytestmark = pytest.mark.django_db

SECRET = "argument-secret-7f3a"


@pytest.fixture
def late_call():
    """Return a waiting call whose deadline has passed, with texts of the agent."""
    call = make_waiting_call(
        arguments={"query": SECRET},
        requester_message=SECRET,
        justification=SECRET,
        evidence=SECRET,
    )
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
    manager = person("bob@entreprise.example", tool)
    other_manager = person("dave@entreprise.example", tool)
    deadline = late_call.deadline

    expire()

    assert sorted(m.to for m in mail.outbox) == [[manager.email], [other_manager.email]]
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


def test_a_refusal_that_is_not_the_deadline_sends_no_email(
    late_call, django_capture_on_commit_callbacks
):
    person("bob@entreprise.example", late_call.tool)
    mail.outbox.clear()

    with django_capture_on_commit_callbacks(execute=True):
        send_call_refused(late_call, "refused_by_rule")

    assert mail.outbox == []


def test_a_refusal_caused_from_an_english_screen_is_mailed_in_french(
    late_call, django_capture_on_commit_callbacks
):
    bob = person("bob@entreprise.example", late_call.tool)
    NotificationChoice.objects.create(person=bob, every_event=True)
    mail.outbox.clear()

    with translation.override("en"), django_capture_on_commit_callbacks(execute=True):
        send_call_refused(late_call, "refused_by_rule")

    assert "Motif\u00a0: Refusé par une règle." in mail.outbox[0].body
