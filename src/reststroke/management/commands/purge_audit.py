"""The command that removes the old audit records (#559).

The host runs it from cron, as it runs ``expire_calls``: reststroke never runs
it by itself. ``--retention-days`` is required and has no default, because the
controller of the data chooses the duration. A missing or invalid value removes
nothing and ends with an error. The command writes one line,
``Removed records: <model>: <n>, ...``, with the models in run order
(``auditentry``, ``decision``, ``call``, ``toolmarkentry``,
``toolapprovalsentry``, ``ruleactivation``, ``ruleremoval``,
``decisionrightentry``, ``groupmembershipentry``, ``personstatusentry``,
``teammanagerentry``, ``agentstateentry``, ``toolreview``, ``ruleversion``). A
run that fails writes the counts of the batches that committed only. See
``reststroke.audit_purge`` for the cut and for the records that stay.
"""

import re
from argparse import ArgumentParser

from django.core.management.base import BaseCommand, CommandError

from reststroke.audit_purge import InvalidRetention, purge_audit


class Command(BaseCommand):
    """Remove the audit records older than the retention that the host gives."""

    help = (
        "Remove the audit records from before midnight (TIME_ZONE) that many "
        "days before today, and write the number removed for each model. "
        "--retention-days is required and has no default."
    )

    def add_arguments(self, parser: ArgumentParser) -> None:
        """Add ``--retention-days``, read by ``handle()`` as text or a number."""
        parser.add_argument(
            "--retention-days",
            default=None,
            help="Whole number of days to keep, 0 or more.",
        )

    def handle(self, *args: object, **options: object) -> None:
        """Purge, then write one line: the number removed for each model."""
        retention = options["retention_days"]
        if retention is None:
            raise CommandError("--retention-days is required: nothing was removed.")
        if isinstance(retention, str):
            if not re.fullmatch(r"[0-9]+", retention):
                raise CommandError(
                    "--retention-days must be a whole number of days: "
                    "nothing was removed."
                )
            retention = int(retention)
        counts: dict[str, int] = {}
        try:
            purge_audit(retention, counts=counts)
        except InvalidRetention as error:
            raise CommandError(f"{error} Nothing was removed.") from error
        finally:
            if counts:
                self._write_counts(counts)

    def _write_counts(self, counts: dict[str, int]) -> None:
        """Write the one line of counts, also when a run stops after some batches."""
        self.stdout.write(
            "Removed records: "
            + ", ".join(f"{name}: {count}" for name, count in counts.items())
        )
