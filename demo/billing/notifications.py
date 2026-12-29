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

An email is in the language of the start (``settings.DEMO_LANGUAGE``), whatever
the screen that caused it: its reader is not the person at that screen.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime

from config.utils.language import in_demo_language
from django.conf import settings
from django.core.mail import send_mail
from django.urls import reverse
from django.utils import formats, timezone
from django.utils.translation import gettext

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


@in_demo_language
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
            gettext("A call to %(tool)s is waiting for a decision")
            % {"tool": f"{server}/{tool}"},
            _text(call_id, server, tool, deadline),
            None,
            [user.email],
        )


@in_demo_language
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
        gettext("Nobody can accept the call to %(tool)s")
        % {"tool": f"{server}/{tool}"},
        gettext(
            "Nobody who has the right to decide this tool can accept this call: "
            "only a superuser can decide it."
        )
        + "\n\n"
        + _text(call_id, server, tool, deadline),
        None,
        list(settings.DEMO_NOTICE_RECIPIENTS),
    )


@in_demo_language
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
    subject = gettext(
        "Reminder: the call to %(tool)s is still waiting for a decision"
    ) % {"tool": f"{server}/{tool}"}
    deciders = deciders_of(call_id)
    if not deciders:
        send_mail(subject, text, None, list(settings.DEMO_NOTICE_RECIPIENTS))
    for user in persons_wanting(deciders, EVENT_DEADLINE_NEAR):
        send_mail(subject, text, None, [user.email])


@in_demo_language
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
    text = gettext(
        "Nobody decided the call to the tool %(tool)s before %(when)s, so it expired.\n"
        "Decision page: %(link)s\n"
    ) % {"tool": f"{server}/{tool}", "when": _when(call.deadline), "link": link}
    subject = gettext("The call to %(tool)s expired with no decision") % {
        "tool": f"{server}/{tool}"
    }
    deciders = deciders_of(call_id)
    if not deciders:
        send_mail(subject, text, None, list(settings.DEMO_NOTICE_RECIPIENTS))
    for user in persons_wanting(deciders, refused_event(DEADLINE_PASSED)):
        send_mail(subject, text, None, [user.email])


@in_demo_language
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
    tool, the reason as the pages show it (``reason_label()``, not the raw
    code) and the link, and no argument value and no text of the agent.
    """
    if code == DEADLINE_PASSED:
        return
    link = settings.DEMO_SITE_URL + reverse("reststroke_inbox:decision", args=[call_id])
    text = gettext(
        "A call to the tool %(tool)s was refused. Reason: %(reason)s.\n"
        "Decision page: %(link)s\n"
    ) % {"tool": f"{server}/{tool}", "reason": reason_label(code), "link": link}
    subject = gettext("The call to %(tool)s was refused") % {"tool": f"{server}/{tool}"}
    for user in persons_wanting(deciders_of(call_id), refused_event(code)):
        send_mail(subject, text, None, [user.email])


def _when(moment: datetime) -> str:
    local = timezone.localtime(moment)
    return gettext("%(date)s at %(time)s") % {
        "date": formats.date_format(local, "SHORT_DATE_FORMAT"),
        "time": formats.time_format(local, "TIME_FORMAT"),
    }


def _text(
    call_id: str,
    server: str,
    tool: str,
    deadline: datetime,
    *,
    reminder: bool = False,
) -> str:
    link = settings.DEMO_SITE_URL + reverse("reststroke_inbox:decision", args=[call_id])
    values = {"tool": f"{server}/{tool}", "when": _when(deadline), "link": link}
    if reminder:
        return (
            gettext(
                "Reminder: a call to the tool %(tool)s is waiting for a decision.\n"
                "Without a decision before %(when)s, it will be refused.\n"
                "Decision page: %(link)s\n"
            )
            % values
        )
    return (
        gettext(
            "A call to the tool %(tool)s is waiting for a decision.\n"
            "Without a decision before %(when)s, it will be refused.\n"
            "Decision page: %(link)s\n"
        )
        % values
    )
