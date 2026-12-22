"""The command that removes the old audit records (#559).

The host runs it from cron, as it runs ``expire_calls``: reststroke never runs
it by itself. The retention is the setting ``RESTSTROKE_AUDIT_RETENTION_DAYS``,
a whole number of days, 0 or more. It has no default, because the controller of
the data chooses the duration, and a project that does not set it still starts.
A run with the setting unset or invalid (a boolean, a text, a negative number or
a number too large for a date) removes nothing and ends with an error that names
the setting. The command takes no argument. The command writes one line,
``Removed records: <model>: <n>, ...``, with the models in run order
(``auditentry``, ``decision``, ``call``, ``toolmarkentry``,
``toolapprovalsentry``, ``ruleactivation``, ``ruleremoval``,
``decisionrightentry``, ``groupmembershipentry``, ``personstatusentry``,
``teammanagerentry``, ``agentstateentry``, ``toolreview``, ``ruleversion``). A
run that fails writes the counts of the batches that committed only. See
``reststroke.audit_purge`` for the cut and for the records that stay.
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from reststroke.audit_purge import InvalidRetention, purge_audit

SETTING = "RESTSTROKE_AUDIT_RETENTION_DAYS"


class Command(BaseCommand):
    """Remove the audit records older than the retention that the host sets."""

    help = (
        "Remove the audit records from before midnight (TIME_ZONE) that many "
        "days before today, and write the number removed for each model. "
        "The retention is the setting RESTSTROKE_AUDIT_RETENTION_DAYS, which "
        "has no default."
    )

    def handle(self, *args: object, **options: object) -> None:
        """Purge, then write one line: the number removed for each model."""
        if not hasattr(settings, SETTING):
            raise CommandError(f"{SETTING} is required: nothing was removed.")
        retention = getattr(settings, SETTING)
        counts: dict[str, int] = {}
        try:
            purge_audit(retention, counts=counts)
        except InvalidRetention as error:
            raise CommandError(f"{SETTING}: {error} Nothing was removed.") from error
        finally:
            if counts:
                self._write_counts(counts)

    def _write_counts(self, counts: dict[str, int]) -> None:
        """Write the one line of counts, also when a run stops after some batches."""
        self.stdout.write(
            "Removed records: "
            + ", ".join(f"{name}: {count}" for name, count in counts.items())
        )
