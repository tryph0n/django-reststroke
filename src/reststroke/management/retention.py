"""The base of the commands that a host runs on a schedule with a retention setting.

``purge_audit`` (#559) and ``empty_content`` (#83) read a number of days from a
setting that has no default, run a function that takes it, and write the counts
of the batches that committed. This class holds that shared part.
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from reststroke.audit_purge import InvalidRetention


class RetentionCommand(BaseCommand):
    """Run a function with the retention of a setting, then write its counts.

    Subclasses set the three attributes and implement ``run()``.

    Attributes:
        setting: The name of the setting that holds the retention in days.
        counts_title: The start of the line of counts, for example
            ``Removed records``.
        nothing_done: What the error says was not done, for example ``removed``.
    """

    setting: str
    counts_title: str
    nothing_done: str

    def run(self, retention: object, counts: dict[str, int]) -> None:
        """Run the work; fill ``counts`` after each batch that committed."""
        raise NotImplementedError

    def handle(self, *args: object, **options: object) -> None:
        """Check the setting, run, then write one line of counts."""
        if not hasattr(settings, self.setting):
            raise CommandError(
                f"{self.setting} is required: nothing was {self.nothing_done}."
            )
        counts: dict[str, int] = {}
        try:
            self.run(getattr(settings, self.setting), counts)
        except InvalidRetention as error:
            raise CommandError(
                f"{self.setting}: {error} Nothing was {self.nothing_done}."
            ) from error
        finally:
            if counts:
                self._write_counts(counts)

    def _write_counts(self, counts: dict[str, int]) -> None:
        """Write the one line of counts, also when a run stops after some batches."""
        self.stdout.write(
            f"{self.counts_title}: "
            + ", ".join(f"{name}: {count}" for name, count in counts.items())
        )
