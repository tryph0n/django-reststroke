from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class NotificationChoice(models.Model):
    """The events that send a person a message (#505).

    At most one row per person. ``every_event`` covers each event, also an event
    or a refusal code that a later version adds. Else ``events`` lists the
    stored event names (see ``reststroke.signals``), and an empty list means no
    event. A person with no row gets the default of
    ``reststroke.signals.DEFAULT_EVENTS``. The row changes who gets a message and
    nothing else: no call, no right, no deadline. It goes with the person and
    never blocks their removal.
    """

    person = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reststroke_notification_choice",
        verbose_name=_("person"),
    )
    every_event = models.BooleanField(_("every event"), default=False)
    events = models.JSONField(_("events"), default=list, blank=True)

    class Meta:
        verbose_name = _("notification choice")
        verbose_name_plural = _("notification choices")

    def __str__(self) -> str:
        return str(self.person)
