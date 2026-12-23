"""The command that empties the content of finished calls (#83).

The host runs it from cron, as it runs ``purge_audit``: reststroke never runs it
by itself. The retention is the setting ``RESTSTROKE_CONTENT_RETENTION_DAYS``, a
whole number of days, 0 or more. It has no default, because the controller of
the data chooses the duration, and a project that does not set it still starts.
A run with the setting unset or invalid (a boolean, a text, a negative number or
a number too large for a date) empties nothing and ends with an error that names
the setting. The command takes no argument and writes one line,
``Emptied content: call: <n>, decision: <n>``. A run that fails writes the
counts of the batches that committed only. See ``reststroke.content_emptying``
for the cut and for the calls that keep their content.
"""

from reststroke.content_emptying import empty_content
from reststroke.management.retention import RetentionCommand
from reststroke.scheduled_jobs import CONTENT_RETENTION_SETTING


class Command(RetentionCommand):
    """Empty the content of the finished calls older than the retention."""

    help = (
        "Empty the arguments, texts and decision reasons of the finished calls "
        "whose last audit entry is from before midnight (TIME_ZONE) that many "
        "days before today, and write the number emptied. The retention is the "
        "setting RESTSTROKE_CONTENT_RETENTION_DAYS, which has no default."
    )
    setting = CONTENT_RETENTION_SETTING
    counts_title = "Emptied content"
    nothing_done = "emptied"

    def run(self, retention: object, counts: dict[str, int]) -> None:
        """Empty; ``counts`` gets the number of calls and of decisions."""
        empty_content(retention, counts=counts)

    def total(self, counts: dict[str, int]) -> int:
        """Return the calls emptied, not the decisions."""
        return counts["call"]
