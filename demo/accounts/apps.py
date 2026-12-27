from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class AccountsConfig(AppConfig):
    """The user accounts of the demo."""

    name = "accounts"
    verbose_name = _("Accounts")
