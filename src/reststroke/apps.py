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
        """Check the settings, register the system check, connect the signals.

        Raises:
            ImproperlyConfigured: A bounded ``RESTSTROKE_*`` setting holds a bad
                value (see ``reststroke.settings_check``).
        """
        from reststroke.settings_check import check_settings

        check_settings()
        from django.core.checks import register

        from reststroke.checks import check_installation

        register(check_installation)
        from reststroke import (  # noqa: F401
            agent_lists,
            membership_entries,
            person_status_entries,
            right_entries,
            rule_removals,
            team_manager_entries,
        )
