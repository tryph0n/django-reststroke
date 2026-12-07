"""The scheduled command that ends the calls whose time is over (#183, #185).

It expires the pending calls past their deadline, and gives the outcome
"unknown" to the forwarded calls that got no report from the gate within the
delay. A host runs it every minute from cron: see the page "Install in your
project" of the documentation (doc/getting-started/install.md).
"""

from django.core.management.base import BaseCommand

from reststroke.calls.expiries import expire_calls
from reststroke.calls.outcomes import give_unknown_outcomes


class Command(BaseCommand):
    """Expire the calls past their deadline, close the late outcomes, print counts."""

    help = (
        "Move the pending calls past their deadline to the status expired, and "
        'give the outcome "unknown" to the forwarded calls with no report within '
        "the delay."
    )

    def handle(self, *args: object, **options: object) -> None:
        """Do both passes, then write one summary line with numbers only."""
        expired = expire_calls()
        unknown = give_unknown_outcomes()
        self.stdout.write(f"Expired calls: {expired}, unknown outcomes: {unknown}")
