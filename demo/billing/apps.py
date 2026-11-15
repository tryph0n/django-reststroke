from django.apps import AppConfig


class BillingConfig(AppConfig):
    """The billing back office of the demo: customers, invoices, credit notes."""

    name = "billing"
    verbose_name = "Facturation"
