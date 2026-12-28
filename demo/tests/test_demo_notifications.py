from datetime import UTC

import pytest
from billing.notifications import tell_of_the_refusal
from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone, translation
from scripted_agent import script

from reststroke.calls.arrivals import receive_call
from reststroke.models import Call, DecisionRight
from reststroke.statuses import CallStatus
from reststroke.utils.codes import NOT_ALLOWED

pytestmark = pytest.mark.django_db

SECRET_VALUE = "valeur-secrete-4c1e"
SECRET_TEXT = "texte-de-lagent-4c1e"


@pytest.fixture
def loaded():
    call_command("seed_demo", verbosity=0)


def send_credit_note(commit):
    with commit():
        receive_call(
            agent_key=script.AGENT_KEY,
            requester="alice@acme.example",
            server="billing",
            tool="issue_credit_note",
            session_reference="session-notify",
            origin_reference="origin-notify",
            arguments={
                "invoice": "F-2026-001",
                "amount": SECRET_VALUE,
                "reason": "Livraison en retard",
            },
            requester_message=SECRET_TEXT,
            justification=SECRET_TEXT,
            evidence=SECRET_TEXT,
        )
    return Call.objects.latest("pk")


@pytest.fixture
def commit(django_capture_on_commit_callbacks):
    return lambda: django_capture_on_commit_callbacks(execute=True)


def test_a_call_that_waits_sends_an_email_with_the_link_to_each_decider(
    loaded, commit, mailoutbox
):
    call = send_credit_note(commit)

    assert call.status == CallStatus.PENDING
    assert sorted(mail.to for mail in mailoutbox) == [
        ["bob@acme.example"],
        ["dave@acme.example"],
    ]
    link = "http://127.0.0.1:8000" + reverse(
        "reststroke_inbox:decision", args=[call.pk]
    )
    for mail in mailoutbox:
        assert link in mail.body
        assert "billing/issue_credit_note" in mail.subject


def test_the_email_holds_no_argument_value_and_no_text_of_the_agent(
    loaded, commit, mailoutbox
):
    send_credit_note(commit)

    assert mailoutbox
    for mail in mailoutbox:
        text = f"{mail.subject}\n{mail.body}"
        for leaked in (SECRET_VALUE, SECRET_TEXT, "F-2026-001", "Livraison"):
            assert leaked not in text


def test_the_deadline_in_the_email_is_in_paris_time(loaded, commit, mailoutbox):
    call = send_credit_note(commit)

    local = timezone.localtime(call.deadline)
    assert f"{call.deadline.astimezone(UTC):%d/%m/%Y à %H:%M}" not in mailoutbox[0].body
    assert f"{local:%d/%m/%Y à %H:%M}" in mailoutbox[0].body


def test_with_no_person_the_recipients_of_the_demo_get_a_notice_and_no_one_else(
    loaded, commit, mailoutbox
):
    DecisionRight.objects.all().delete()

    call = send_credit_note(commit)

    assert [mail.to for mail in mailoutbox] == [["support@acme.example"]]
    notice = mailoutbox[0]
    assert "seul un superutilisateur" in notice.body
    assert str(call.pk) in notice.body
    assert SECRET_VALUE not in notice.body + notice.subject


@pytest.mark.django_db(transaction=True)
def test_the_first_load_of_the_demo_sends_no_email_and_keeps_the_receivers(
    commit, mailoutbox
):
    call_command("seed_demo", verbosity=0)
    assert Call.objects.filter(status=CallStatus.PENDING).exists()
    assert mailoutbox == []

    send_credit_note(commit)
    assert mailoutbox


@pytest.mark.parametrize(
    ("language", "screen", "first_line", "when_word"),
    [
        pytest.param(
            "en", "fr", "A call to the tool billing/issue_credit_note", " at ", id="en"
        ),
        pytest.param(
            "fr", "en", "Un appel à l’outil billing/issue_credit_note", " à ", id="fr"
        ),
    ],
)
def test_an_email_is_in_the_language_of_the_start_whatever_the_screen(
    language, screen, first_line, when_word, loaded, commit, mailoutbox
):
    with override_settings(DEMO_LANGUAGE=language), translation.override(screen):
        call = send_credit_note(commit)
        tell_of_the_refusal(
            None, str(call.pk), "billing", "issue_credit_note", NOT_ALLOWED
        )

    local = timezone.localtime(call.deadline)
    date = f"{local:%m/%d/%Y}" if language == "en" else f"{local:%d/%m/%Y}"
    refusal = mailoutbox[-1]
    assert [mail.body.startswith(first_line) for mail in mailoutbox[:2]] == [True] * 2
    assert f"{date}{when_word}" in mailoutbox[0].body
    assert refusal.body.startswith(first_line)
    assert ("Decision page:" in refusal.body) == (language == "en")
