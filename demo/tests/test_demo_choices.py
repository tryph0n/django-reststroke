import pytest
from arrival_requests import arrival_answer, arrival_body
from billing.notifications import muted
from demo_gate_keys import gate_client
from django.conf import settings
from django.core import mail
from django.urls import reverse
from requesters import make_known
from tools import person, search_tool

from reststroke.models import Call, NotificationChoice
from reststroke.signals import (
    call_deadline_near,
    call_refused,
    call_waiting,
    send_call_refused,
)

pytestmark = pytest.mark.django_db

SECRET = "argument-secret-7f3a"
SIGNALS = {"call_waiting": call_waiting, "call_deadline_near": call_deadline_near}


@pytest.fixture
def call():
    make_known(search_tool())
    answer = arrival_answer(
        gate_client(),
        **arrival_body(
            arguments={"query": SECRET},
            requester_message=SECRET,
            justification=SECRET,
            evidence=SECRET,
        ),
    )
    mail.outbox.clear()
    return Call.objects.get(pk=answer["call"])


def refuse(call, code, commit):
    with commit(execute=True):
        send_call_refused(call, code)


@pytest.mark.parametrize(
    "event", ["call_waiting", "call_deadline_near", "deadline_passed"]
)
def test_a_decider_who_turned_the_event_off_gets_no_email_and_the_others_do(
    call, event
):
    bob = person("bob", call.tool, email="bob@entreprise.example")
    dave = person("dave", call.tool, email="dave@entreprise.example")
    NotificationChoice.objects.create(person=bob, events=[])
    values = {
        "call_id": str(call.pk),
        "server": call.tool.server,
        "tool": call.tool.name,
    }

    if event == "deadline_passed":
        call_refused.send(sender=Call, code=event, **values)
    else:
        SIGNALS[event].send(sender=Call, deadline=call.deadline, **values)

    assert [m.to for m in mail.outbox] == [[dave.email]]


def test_every_event_gets_one_email_for_the_refusal_at_the_deadline_not_two(
    call, django_capture_on_commit_callbacks
):
    bob = person("bob", call.tool, email="bob@entreprise.example")
    NotificationChoice.objects.create(person=bob, every_event=True)

    refuse(call, "deadline_passed", django_capture_on_commit_callbacks)

    assert [m.to for m in mail.outbox] == [[bob.email]]


def test_a_decider_who_chose_the_refusal_code_gets_one_email_without_secrets(
    call, django_capture_on_commit_callbacks
):
    bob = person("bob", call.tool, email="bob@entreprise.example")
    NotificationChoice.objects.create(person=bob, events=["refused:refused_by_rule"])

    refuse(call, "refused_by_rule", django_capture_on_commit_callbacks)

    assert [m.to for m in mail.outbox] == [[bob.email]]
    text = mail.outbox[0].subject + mail.outbox[0].body
    link = settings.DEMO_SITE_URL + reverse(
        "reststroke_inbox:decision", args=[str(call.pk)]
    )
    for kept in (call.tool.server, call.tool.name, "refused_by_rule", link):
        assert kept in text
    assert SECRET not in text


def test_every_event_gets_the_refusal_and_another_code_or_no_choice_gets_none(
    call, django_capture_on_commit_callbacks
):
    everything = person("all", call.tool, email="all@entreprise.example")
    other = person("other", call.tool, email="other@entreprise.example")
    person("default", call.tool, email="default@entreprise.example")
    NotificationChoice.objects.create(person=everything, every_event=True)
    NotificationChoice.objects.create(person=other, events=["refused:agent_disabled"])

    refuse(call, "refused_by_rule", django_capture_on_commit_callbacks)

    assert [m.to for m in mail.outbox] == [[everything.email]]


def test_a_refusal_of_a_call_that_no_longer_exists_sends_no_email(call):
    bob = person("bob", call.tool, email="bob@entreprise.example")
    NotificationChoice.objects.create(person=bob, every_event=True)

    call_refused.send(
        sender=Call,
        call_id="999999",
        server="billing",
        tool="x",
        code="refused_by_rule",
    )

    assert mail.outbox == []


def test_the_load_of_the_demo_mutes_the_refusal_receiver_and_connects_it_again(
    call, django_capture_on_commit_callbacks
):
    person_ = person("bob", call.tool, email="bob@entreprise.example")
    NotificationChoice.objects.create(person=person_, every_event=True)

    with muted():
        refuse(call, "refused_by_rule", django_capture_on_commit_callbacks)
    assert mail.outbox == []

    refuse(call, "refused_by_rule", django_capture_on_commit_callbacks)
    assert len(mail.outbox) == 1
