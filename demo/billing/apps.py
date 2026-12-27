from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class BillingConfig(AppConfig):
    """The billing back office of the demo: customers, invoices, credit notes."""

    name = "billing"
    verbose_name = _("Billing")

    def ready(self) -> None:
        """Connect the receivers of ``billing.notifications`` to the three signals."""
        from billing.notifications import connect

        connect()
