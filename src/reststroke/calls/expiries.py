"""The expiry of the calls that nobody decided, the refusal of the open calls of an ended key, and the reminder."""

from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import DateTimeField, DurationField, ExpressionWrapper, F, Value
from django.utils import timezone

from reststroke.models import Call
from reststroke.settings_check import check_seconds
from reststroke.signals import send_call_deadline_near, send_call_refused
from reststroke.statuses import OPEN_STATUSES, CallStatus
from reststroke.utils.codes import AGENT_KEY_ENDED, DEADLINE_PASSED
from reststroke.utils.days import day_of


def expire_calls() -> int:
    """Move each pending call past its deadline to "expired"; return how many.

    Each expired call gets an audit entry with no actor, the code
    ``deadline_passed`` and the fingerprint computed again; the gate then gets
    "no" with this code (#183). No decision is written: no rule and no person
    decides an expired call. Only a pending call expires: an accepted call
    that the agent does not send keeps its status (``refuse_ended_key_calls()``
    refuses it when the key of its agent ended).

    The calls are locked, and a call that another transaction holds, such as a
    decision, is skipped: the decision ends first, and if the call still
    waits, the next pass expires it. So a call gets one outcome.
    """
    with transaction.atomic():
        calls = list(
            Call.objects.select_for_update(skip_locked=True).filter(
                status=CallStatus.PENDING, deadline__lte=timezone.now()
            )
        )
        for call in calls:
            call.move_to(
                CallStatus.EXPIRED,
                fingerprint=call.compute_fingerprint(),
                reason_code=DEADLINE_PASSED,
            )
            send_call_refused(call, DEADLINE_PASSED)
    return len(calls)


def refuse_ended_key_calls() -> int:
    """Refuse each open call of an agent whose key ended; return how many (#729).

    A key ended when the current day in ``TIME_ZONE`` is after its ``key_end_date``;
    the end date itself is still a day of the key, and an agent with no end date is
    not concerned. Each ``pending`` or ``accepted`` call of such an agent moves to
    "refused" with the code ``agent_key_ended``: one audit entry with no actor and
    the fingerprint computed again, no decision, and one ``call_refused`` signal
    after the commit, as the disable of the agent does. No request of the gate is
    needed: in key mode the gate sends none for an ended key. The refusal is for
    good: a later change of the end date does not open the call again.

    Only the calls are locked (``of=("self",)``), and a call that another
    transaction holds, such as a decision or a forward, is skipped: that change
    ends first, and if the call is still open the next pass refuses it. So a call
    gets one outcome. The agent row is read in the same statement and never
    locked: ``Agent.save()`` locks the agent, then its calls, and a pass that
    held a call and waited for the agent could deadlock with it.
    """
    today = day_of(timezone.now())
    with transaction.atomic():
        calls = list(
            Call.objects.select_for_update(skip_locked=True, of=("self",)).filter(
                status__in=OPEN_STATUSES, agent__key_end_date__lt=today
            )
        )
        for call in calls:
            call.move_to(
                CallStatus.REFUSED,
                fingerprint=call.compute_fingerprint(),
                reason_code=AGENT_KEY_ENDED,
            )
            send_call_refused(call, AGENT_KEY_ENDED)
    return len(calls)


def reminder_seconds() -> int | None:
    """Return ``RESTSTROKE_REMINDER_SECONDS``, or None when it is not set.

    Raises:
        ImproperlyConfigured: The value is not an int (a boolean, a float, NaN
            and infinity are not), is below 0 or is above
            ``settings_check.MAX_SECONDS`` (ten years): a value that large is at least the
            waiting time of each call and would send no reminder. The start
            check refuses the same values; this one covers a value that
            changes at run time.
    """
    if not hasattr(settings, "RESTSTROKE_REMINDER_SECONDS"):
        return None
    value = settings.RESTSTROKE_REMINDER_SECONDS
    check_seconds("RESTSTROKE_REMINDER_SECONDS", value)
    return value


def send_reminders() -> int:
    """Send ``call_deadline_near`` once for each waiting call near its deadline.

    Return how many reminders were sent. A call gets one when it waits, can
    still be accepted (it has the fingerprint of its arrival, its tool exists
    and its deadline is not past) and has no reminder yet, and when:

    - the setting is not set and half of its waiting time (its deadline minus
      its arrival) has passed, also when this moment passed before this run;
    - or ``RESTSTROKE_REMINDER_SECONDS`` is set, the time left is at most the
      value, and its waiting time is longer than the value. The value 0 sends
      none.

    The mark ``reminded_at`` is written under the row lock, in the transaction
    that registers the signal for the commit, so a message tells only of a
    stored mark, and two runs at the same time send one. A call that another
    transaction holds, such as a decision, is skipped: the next pass sends the
    reminder if the call still waits.

    Raises:
        ImproperlyConfigured: See ``reminder_seconds``.
    """
    seconds = reminder_seconds()
    if seconds == 0:
        return 0
    now = timezone.now()
    waiting_time = ExpressionWrapper(
        F("deadline") - F("created_at"), output_field=DurationField()
    )
    candidates = Call.objects.select_for_update(skip_locked=True).filter(
        status=CallStatus.PENDING,
        reminded_at__isnull=True,
        tool__isnull=False,
        deadline__gt=now,
    )
    if seconds is None:
        candidates = candidates.annotate(
            reminder_time=ExpressionWrapper(
                F("created_at") + waiting_time / Value(2),
                output_field=DateTimeField(),
            )
        ).filter(reminder_time__lte=now)
    else:
        delay = timedelta(seconds=seconds)
        candidates = candidates.annotate(waiting_time=waiting_time).filter(
            deadline__lte=now + delay, waiting_time__gt=delay
        )
    sent = 0
    with transaction.atomic():
        for call in candidates:
            if call.fingerprint != call.compute_fingerprint():
                continue
            call.reminded_at = now
            call.save(update_fields=["reminded_at"])
            send_call_deadline_near(call)
            sent += 1
    return sent
