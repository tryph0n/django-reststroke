from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class ReststrokeConfig(AppConfig):
    """The reststroke app. Its verbose name heads its section in the admin."""

    name = "reststroke"
    # Lazy: Python reads it when the module loads, before a request activates
    # its language.
    verbose_name = _("Agent action approvals")
