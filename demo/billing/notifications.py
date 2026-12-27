"""The messages of the demo about a call that waits for a person.

Two receivers of ``reststroke.signals.call_waiting`` (the call starts to wait),
one of ``call_deadline_near`` (the reminder) and two of ``call_refused`` (the
call expired at its deadline, and each other refusal), connected in
``BillingConfig.ready()``. Each one that emails the persons who may decide the
call sends only to those who want the event
(``reststroke.signals.persons_wanting()``). An email leaves the system, so each
message holds only data of reststroke (the server, the tool, the deadline) and
the link to the decision view of the call: no argument value and no text of
the agent. The demo uses the console backend, so the email appears in the
terminal of the server.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime

from django.conf import settings
from django.core.mail import send_mail
from django.urls import reverse
from django.utils import timezone, translation

from reststroke.models import Call
from reststroke.pages.reasons import reason_label
from reststroke.rights import deciders_of
from reststroke.signals import (
    EVENT_CALL_WAITING,
    EVENT_DEADLINE_NEAR,
    call_deadline_near,
    call_refused,
    call_waiting,
    persons_wanting,
    refused_event,
)
from reststroke.utils.codes import DEADLINE_PASSED

TELL_UID = "billing.tell_the_deciders"
NOTICE_UID = "billing.warn_when_nobody_decides"
REMIND_UID = "billing.remind_the_deciders"
EXPIRED_UID = "billing.tell_of_the_expiry"
REFUSED_UID = "billing.tell_of_the_refusal"


def connect() -> None:
    """Connect the receivers to the three signals."""
    call_waiting.connect(tell_the_deciders, dispatch_uid=TELL_UID)
    call_waiting.connect(warn_when_nobody_decides, dispatch_uid=NOTICE_UID)
    call_deadline_near.connect(remind_the_deciders, dispatch_uid=REMIND_UID)
    call_refused.connect(tell_of_the_expiry, dispatch_uid=EXPIRED_UID)
    call_refused.connect(tell_of_the_refusal, dispatch_uid=REFUSED_UID)


@contextmanager
def muted() -> Iterator[None]:
    """Disconnect the receivers in the block, then connect them again.

    The load of the demo uses it: its history of calls is not news, so it sends
    no message.
    """
    call_waiting.disconnect(dispatch_uid=TELL_UID)
    call_waiting.disconnect(dispatch_uid=NOTICE_UID)
    call_deadline_near.disconnect(dispatch_uid=REMIND_UID)
    call_refused.disconnect(dispatch_uid=EXPIRED_UID)
    call_refused.disconnect(dispatch_uid=REFUSED_UID)
    try:
        yield
    finally:
        connect()


def tell_the_deciders(
    sender: object,
    call_id: str,
    server: str,
    tool: str,
    deadline: datetime,
    **kwargs: object,
) -> None:
    """Send an email with the link of the call to each decider who wants it."""
    for user in persons_wanting(deciders_of(call_id), EVENT_CALL_WAITING):
        send_mail(
            f"Un appel à {server}/{tool} attend une décision",
            _text(call_id, server, tool, deadline),
            None,
            [user.email],
        )


def warn_when_nobody_decides(
    sender: object,
    call_id: str,
    server: str,
    tool: str,
    deadline: datetime,
    **kwargs: object,
) -> None:
    """Send a notice to the demo recipients when no person may decide the call."""
    if deciders_of(call_id):
        return
    send_mail(
        f"Aucune personne ne peut accepter l’appel à {server}/{tool}",
        "Aucune personne qui a le droit de décider cet outil ne peut accepter "
        "cet appel\u00a0: seul un superutilisateur peut le décider.\n\n"
        + _text(call_id, server, tool, deadline),
        None,
        list(settings.DEMO_NOTICE_RECIPIENTS),
    )


def remind_the_deciders(
    sender: object,
    call_id: str,
    server: str,
    tool: str,
    deadline: datetime,
    **kwargs: object,
) -> None:
    """Remind each person who may decide the call and wants it, before its deadline.

    When no person may decide it, the demo recipients get the reminder.
    """
    text = _text(call_id, server, tool, deadline, reminder=True)
    subject = f"Rappel\u00a0: l’appel à {server}/{tool} attend toujours une décision"
    deciders = deciders_of(call_id)
    if not deciders:
        send_mail(subject, text, None, list(settings.DEMO_NOTICE_RECIPIENTS))
    for user in persons_wanting(deciders, EVENT_DEADLINE_NEAR):
        send_mail(subject, text, None, [user.email])


def tell_of_the_expiry(
    sender: object,
    call_id: str,
    server: str,
    tool: str,
    code: str,
    **kwargs: object,
) -> None:
    """Tell each person who may decide the tool that a call expired.

    Only the refusal at the deadline sends an email: only then did the persons
    who may decide miss a call that waited for them. The requester gets none,
    because the agent already gets the error ``call_expired``. When no person
    may decide the tool, the demo recipients get it.
    """
    if code != DEADLINE_PASSED:
        return
    link = settings.DEMO_SITE_URL + reverse("reststroke_inbox:decision", args=[call_id])
    call = Call.objects.get(pk=call_id)
    local = timezone.localtime(call.deadline)
    text = (
        f"Un appel à l’outil {server}/{tool} a expiré\u00a0: personne n’a décidé "
        f"avant le {local:%d/%m/%Y à %H:%M}.\n"
        f"Page de décision\u00a0: {link}\n"
    )
    subject = f"L’appel à {server}/{tool} a expiré sans décision"
    deciders = deciders_of(call_id)
    if not deciders:
        send_mail(subject, text, None, list(settings.DEMO_NOTICE_RECIPIENTS))
    for user in persons_wanting(deciders, refused_event(DEADLINE_PASSED)):
        send_mail(subject, text, None, [user.email])


def tell_of_the_refusal(
    sender: object,
    call_id: str,
    server: str,
    tool: str,
    code: str,
    **kwargs: object,
) -> None:
    """Tell each decider who chose this refusal code that a call was refused.

    The refusal at the deadline has its own receiver. A refusal with no call or
    no tool has no decider, so it sends none. The text holds the server, the
    tool, the reason as the pages show it in French (``reason_label()``, not the
    raw code) and the link, and no argument value and no text of the agent.
    """
    if code == DEADLINE_PASSED:
        return
    link = settings.DEMO_SITE_URL + reverse("reststroke_inbox:decision", args=[call_id])
    # The mail is in French, whatever the language of the screen that refused.
    with translation.override(settings.LANGUAGE_CODE):
        reason = reason_label(code)
    text = (
        f"Un appel à l’outil {server}/{tool} a été refusé. Motif\u00a0: "
        f"{reason}.\n"
        f"Page de décision\u00a0: {link}\n"
    )
    subject = f"L’appel à {server}/{tool} a été refusé"
    for user in persons_wanting(deciders_of(call_id), refused_event(code)):
        send_mail(subject, text, None, [user.email])


def _text(
    call_id: str,
    server: str,
    tool: str,
    deadline: datetime,
    *,
    reminder: bool = False,
) -> str:
    link = settings.DEMO_SITE_URL + reverse("reststroke_inbox:decision", args=[call_id])
    local = timezone.localtime(deadline)
    first = "Rappel\u00a0: un appel" if reminder else "Un appel"
    return (
        f"{first} à l’outil {server}/{tool} attend une décision.\n"
        f"Sans décision avant le {local:%d/%m/%Y à %H:%M}, il sera refusé.\n"
        f"Page de décision\u00a0: {link}\n"
    )
