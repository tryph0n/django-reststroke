"""The command that removes the old audit records.

The host runs it from cron, as it runs ``expire_calls``: reststroke never runs
it by itself. The retention is the setting ``RESTSTROKE_AUDIT_RETENTION_DAYS``,
a whole number of days, 0 or more. It has no default, because the controller of
the data chooses the duration, and a project that does not set it still starts.
A run with the setting unset or invalid (a boolean, a text, a negative number or
a number too large for a date) removes nothing and ends with an error that names
the setting. The command takes no argument. The command writes one line,
``Removed records: <model>: <n>, ...``, with the models in run order
(``auditentry``, ``decision``, ``call``, ``toolmarkentry``,
``toolapprovalsentry``, ``toolmainargumententry``, ``ruleactivation``,
``ruleremoval``, ``decisionrightentry``, ``groupmembershipentry``,
``personstatusentry``, ``teammanagerentry``, ``agentstateentry``, ``toolreview``,
``ruleversion``, ``scheduledjobrun``, the model of the history of the runs). A run
that fails writes the counts of the batches that committed only. See
``reststroke.audit_purge`` for the cut and for the records that stay.
"""

from reststroke.audit_purge import purge_audit
from reststroke.management.retention import RetentionCommand
from reststroke.scheduled_jobs import AUDIT_RETENTION_SETTING


class Command(RetentionCommand):
    """Remove the audit records older than the retention that the host sets."""

    help = (
        "Remove the audit records from before midnight (TIME_ZONE) that many "
        "days before today, and write the number removed for each model. "
        "The retention is the setting RESTSTROKE_AUDIT_RETENTION_DAYS, which "
        "has no default."
    )
    setting = AUDIT_RETENTION_SETTING
    counts_title = "Removed records"
    nothing_done = "removed"

    def run(self, retention: object, counts: dict[str, int]) -> None:
        """Purge; ``counts`` gets the number removed for each model."""
        purge_audit(retention, counts=counts)
