from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class ReststrokeConfig(AppConfig):
    """The reststroke app. Its verbose name heads its section in the admin."""

    name = "reststroke"
    # Set here, so that the migrations of reststroke do not depend on the
    # DEFAULT_AUTO_FIELD of the host.
    default_auto_field = "django.db.models.BigAutoField"
    # Lazy: Python reads it when the module loads, before a request activates
    # its language.
    verbose_name = _("Agent action approvals")

    def ready(self) -> None:
        """Connect the signals that refuse the calls of a requester who left a list."""
        from reststroke import agent_lists  # noqa: F401
