from django.apps import AppConfig


class BillingConfig(AppConfig):
    """The billing back office of the demo: customers, invoices, credit notes."""

    name = "billing"
    verbose_name = "Facturation"

    def ready(self) -> None:
        """Connect the receivers of ``billing.notifications`` to the three signals."""
        from billing.notifications import connect

        connect()
