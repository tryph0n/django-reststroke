"""The scheduled command that expires the calls past their deadline (#183).

A host runs it every minute from cron: see the developer guide of the README.
"""

from django.core.management.base import BaseCommand

from reststroke.expiries import expire_calls


class Command(BaseCommand):
    """Expire the pending calls past their deadline, then print how many."""

    help = "Move the pending calls past their deadline to the status expired."

    def handle(self, *args: object, **options: object) -> None:
        """Expire the calls, then write one summary line with numbers only."""
        self.stdout.write(f"Expired calls: {expire_calls()}")
