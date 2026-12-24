"""The expiry of the calls that nobody decided, the refusal of the open calls of an ended key, and the reminder."""

from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.db.models import (
    DateTimeField,
    DurationField,
    ExpressionWrapper,
    F,
    QuerySet,
    Value,
)
from django.utils import timezone

from reststroke.models import Call
from reststroke.settings_check import check_seconds
from reststroke.signals import send_call_deadline_near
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
    waits, the next pass expires it. A call is also left to the next pass when
    the row of its requester is locked by a save of that person that changes a
    unique field (a rename): see ``_move_unheld_calls()`` (#745). So a call
    gets one outcome.
    """
    with transaction.atomic():
        return _move_unheld_calls(
            Call.objects.select_for_update(skip_locked=True).filter(
                status=CallStatus.PENDING, deadline__lte=timezone.now()
            ),
            DEADLINE_PASSED,
            CallStatus.EXPIRED,
        )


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

    The select locks only the calls (``of=("self",)``), not the agent row, and a
    call that another transaction holds, such as a decision or a forward, is skipped: that change
    ends first, and if the call is still open the next pass refuses it. A call is
    also left to the next pass when the row of its requester is locked by a save
    of that person that changes a unique field (#745, ``_move_unheld_calls()``).
    So a call gets one outcome. The agent row is read in the same statement and never
    locked: ``Agent.save()`` locks the agent, then its calls, and a pass that
    held a call and waited for the agent could deadlock with it.
    """
    # The same test as ``has_ended()`` in ``utils/days.py``: the day is after the end date.
    today = day_of(timezone.now())
    with transaction.atomic():
        return _move_unheld_calls(
            Call.objects.select_for_update(skip_locked=True, of=("self",)).filter(
                status__in=OPEN_STATUSES, agent__key_end_date__lt=today
            ),
            AGENT_KEY_ENDED,
        )


def _lock_requester_rows(requester_ids: set) -> set:
    """Lock the rows of these persons for key share, in pk order; return the ids got.

    A row that a transaction holds in ``FOR UPDATE`` is skipped, not waited for.
    Django has no ``FOR KEY SHARE``, so the statement is raw SQL on the user table.
    """
    meta = get_user_model()._meta
    table = connection.ops.quote_name(meta.db_table)
    pk = connection.ops.quote_name(meta.pk.column)
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT {pk} FROM {table} WHERE {pk} = ANY(%s) ORDER BY {pk}"
            " FOR KEY SHARE SKIP LOCKED",
            [list(requester_ids)],
        )
        return {row[0] for row in cursor.fetchall()}


def _move_unheld_calls(
    locked_calls: QuerySet, code: str, new_status: str = CallStatus.REFUSED
) -> int:
    """Move the locked calls whose requester row is free to ``new_status``; return how many.

    The audit entry of each call cites its requester, and PostgreSQL checks that
    foreign key at the commit with ``FOR KEY SHARE`` on the row of the person. A
    save of the user page that renames the person holds that row in ``FOR UPDATE``
    and may wait for a call that this pass holds: the pass would then wait for the
    row at its commit, and PostgreSQL would end one of the two (#745). So the pass
    takes the key share of each requester row first, without waiting, and moves
    only the calls whose row it got; it never waits for a person row while it
    holds a call. A call left here keeps its status and the next pass moves it.
    Must run inside ``transaction.atomic()``, with the queryset of the locked calls.
    """
    calls = list(locked_calls)
    if not calls:
        return 0
    free = _lock_requester_rows({call.requester_id for call in calls})
    moved = [call for call in calls if call.requester_id in free]
    for call in moved:
        call.refuse(code, new_status=new_status)
    return len(moved)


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
