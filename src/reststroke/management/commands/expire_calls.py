"""The scheduled command that ends the calls whose time is over (#183, #185).

It first refuses each pending or accepted call of an agent whose key ended before
the current day (code ``agent_key_ended``, #729; this pass has no count in the
summary line). It expires the pending calls past their deadline (each sends the
signal ``call_refused`` with the code ``deadline_passed``, unless
``RESTSTROKE_REFUSAL_SIGNAL`` is ``False``), and gives the outcome
"unknown" to the forwarded calls that got no report from the gate within the
delay. Then it sends one reminder (the signal ``call_deadline_near``) for each
pending call near its deadline: when half of its waiting time has passed, or,
when ``RESTSTROKE_REMINDER_SECONDS`` is set, when the time left is at most this
value (0 sends none). A host runs it on a schedule: see the page "Run the
scheduled jobs" of the documentation (doc/how-to/scheduled-jobs.md).
"""

import logging

from django.core.management.base import BaseCommand, CommandError

from reststroke.calls.expiries import (
    expire_calls,
    refuse_ended_key_calls,
    send_reminders,
)
from reststroke.calls.outcomes import give_unknown_outcomes
from reststroke.scheduled_runs import recorded_run
from reststroke.utils.log_fields import (
    Event,
    log_fields,
)

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    """Refuse the calls of an ended key, expire the calls past their deadline, close the late outcomes, remind."""

    help = (
        "Refuse the open calls of an agent whose key ended (code agent_key_ended), move the pending calls past their deadline to the status expired (each "
        "sends the signal call_refused, unless RESTSTROKE_REFUSAL_SIGNAL is False), give "
        'the outcome "unknown" to the forwarded calls with no report within the '
        "delay, then send the reminder for each pending call near its deadline (at half "
        "of its waiting time, or RESTSTROKE_REMINDER_SECONDS before it)."
    )

    def handle(self, *args: object, **options: object) -> None:
        """Record the run and do the passes (see ``_passes()``)."""
        with recorded_run(self):
            self._passes()

    def _passes(self) -> None:
        """Do the passes, then write one summary line with numbers only.

        The reminder pass runs last and holds back no expiry and no outcome: an
        error in it is logged and ends the command with an error after the
        summary line. A bad ``RESTSTROKE_REMINDER_SECONDS`` stops the project
        at start, so it reaches this pass only when code changes the setting
        after the start, for example a test with ``override_settings``.
        """
        refuse_ended_key_calls()
        expired = expire_calls()
        unknown = give_unknown_outcomes()
        failure = None
        try:
            reminders = send_reminders()
        except Exception as error:
            logger.exception(
                "The reminder pass of expire_calls failed",
                extra=log_fields(
                    Event.REMINDER_PASS_FAILED, error_type=type(error).__name__
                ),
            )
            reminders = 0
            failure = error
        self.stdout.write(
            f"Expired calls: {expired}, unknown outcomes: {unknown}, "
            f"reminders: {reminders}"
        )
        if failure is not None:
            raise CommandError(f"The reminder pass failed: {failure}") from failure
