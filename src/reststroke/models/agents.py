from collections.abc import Iterable
from typing import Any

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import models, transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from reststroke.models.base import _AppendOnlyModel
from reststroke.statuses import AGENT_KEY_CHANGED, OPEN_STATUSES
from reststroke.utils.codes import AGENT_DISABLED
from reststroke.utils.keys import key_hash, make_key


class Agent(models.Model):
    """An agent that calls tools, known by its key (#190).

    reststroke keeps only the hash of the key (``key_hash``), so what it stores
    cannot give the key back. An agent with no key yet cannot call. The call of
    a disabled agent is refused at entry, and a save that leaves the agent
    disabled, or that writes a new key, refuses its open calls (#243, #266). The
    agent may act only for its ``requesters`` and for the members of its
    ``requester_groups`` (#152): with both empty it acts for nobody. A requester
    who leaves that list loses the open calls of the agent
    (``reststroke.agent_lists``, #267).

    The optional ``key_end_date`` is the last day on which the key works, in the
    time zone of the project (#590). In sign-in mode, a call that arrives after
    it is refused at entry with ``agent_key_ended``, and the forward refuses an
    open call of the agent after it. In key mode, the gate refuses each request
    of the key after it (#591) and stores nothing. No save happens when the day
    passes, so ``save()`` refuses nothing for it: the command ``expire_calls``
    refuses each open call of the agent at its first run after the end day, with
    ``agent_key_ended`` (#729), and the refusal stays when a person moves the
    day later. A new key keeps the day.

    The ``purpose`` says what the agent is for, and the optional ``contact``
    group says whom to ask about it (#443). Both are for display: a change of
    either leaves the open calls open, and the contact gives no right. An
    administrator writes them in the admin, and no route of the gate sets them,
    because reststroke does not trust what an agent sends. The contact is a
    group, not a person, so it holds no personal data, and the delete of the
    group leaves the agent with no contact.

    The permission ``reststroke.stop_agent`` lets a person stop the agent of a
    call that they may decide, from the inbox (#468). It is apart from the
    permission to change an agent, which also makes keys and sets the
    requesters.
    """

    name = models.CharField(_("name"), max_length=255, unique=True)
    key_hash = models.CharField(
        _("key hash"), max_length=64, blank=True, editable=False
    )
    is_active = models.BooleanField(_("active"), default=True)
    requesters = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name="+",
        verbose_name=_("requesters"),
        help_text=_("The persons for whom the agent may act."),
    )
    requester_groups = models.ManyToManyField(
        "auth.Group",
        blank=True,
        related_name="+",
        verbose_name=_("requester groups"),
        help_text=_("The agent may act for each member of these groups."),
    )
    purpose = models.TextField(
        _("purpose"),
        blank=True,
        help_text=_("What the agent is for. The person who decides a call reads it."),
    )
    contact = models.ForeignKey(
        "auth.Group",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name=_("contact group"),
        help_text=_("The group to ask about the agent. It gives no right."),
    )
    key_end_date = models.DateField(
        _("key end date"),
        null=True,
        blank=True,
        help_text=_(
            "Leave empty for no end. The key stops after this day, and so do the "
            "calls of the agent that are still open. The day is included. A new "
            "key keeps this day."
        ),
    )
    created_at = models.DateTimeField(_("created at"), default=timezone.now)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("key_hash",),
                condition=~models.Q(key_hash=""),
                name="reststroke_one_agent_per_key",
            ),
        )
        ordering = ("created_at", "pk")
        permissions = (("stop_agent", _("Can stop an agent from the inbox")),)
        verbose_name = _("agent")
        verbose_name_plural = _("agents")

    def __str__(self) -> str:
        return self.name

    def save(self, *args: Any, **kwargs: Any) -> None:
        """Save the agent; refuse its open calls when it is disabled or gets a new key.

        The refusal is in the transaction of the save, so a disabled agent, or
        an agent whose key changed, never has an open call that the change
        concerns (#243, #266). A save that writes ``is_active`` as false refuses
        them with ``agent_disabled``; a save that writes a ``key_hash`` that
        differs from the stored one refuses them with ``agent_key_changed``. A
        save that keeps the key and the active state (a change of the name, a
        new run of ``seed_demo``) leaves the calls alone. ``QuerySet.update``
        skips this method, as it skips every ``save()``.

        Raises:
            Agent.DoesNotExist: When the agent was loaded, a delete removed its
                row, and the save writes the key hash (a full save, or
                ``update_fields`` with ``key_hash``): a save would insert it
                again, and its key would work again (#550). Nothing is stored.
                Other ``update_fields`` get the error of Django: ``Model.NotUpdated``
                from Django 6.0, a generic ``django.db.DatabaseError`` on 5.2.
        """
        fields = kwargs.get("update_fields")
        with transaction.atomic():
            code = None
            if self.pk is not None and (fields is None or "key_hash" in fields):
                stored = (
                    Agent.objects.select_for_update()
                    .filter(pk=self.pk)
                    .values_list("key_hash", flat=True)
                    .first()
                )
                if stored is None and not self._state.adding:
                    raise Agent.DoesNotExist(f"Agent {self.pk} was deleted.")
                if stored is not None and stored != self.key_hash:
                    code = AGENT_KEY_CHANGED
            super().save(*args, **kwargs)
            if not self.is_active and (fields is None or "is_active" in fields):
                code = AGENT_DISABLED
            if code is not None:
                self._refuse_open_calls(code)

    def _refuse_open_calls(
        self, code: str, requester_ids: Iterable[Any] | None = None
    ) -> None:
        """Refuse each pending or accepted call of the agent, with one audit entry each.

        Only the calls of ``requester_ids`` when it is given.

        The calls are read under a row lock, so a decision or a forward at the
        same time waits and then finds the call refused. The entry has no actor,
        as a refusal at entry: no rule and no person decides it. The code is
        ``agent_disabled``, ``agent_key_changed`` or ``requester_left_list``, and
        the call stays refused when the agent is enabled again, because the key
        may have been in other hands.
        """
        from reststroke.models.calls import Call

        open_calls = Call.objects.select_for_update().filter(
            agent=self, status__in=OPEN_STATUSES
        )
        if requester_ids is not None:
            open_calls = open_calls.filter(requester__in=requester_ids)
        for call in open_calls:
            call.refuse(code)

    def may_act_for(self, requester: Any) -> bool:
        """Return whether the list of the agent names the requester.

        The list names the requester as a person, or through one of the groups
        of the requester. The state of the account plays no part.

        One statement reads the persons and the groups: under READ COMMITTED
        each statement sees one committed state, so two statements could miss
        a requester whom a save of the list moves from one field to the other
        between them (#274). The statement reads the agent row, and locks
        nothing.
        """
        named = Exists(self.requesters.filter(pk=requester.pk)) | Exists(
            requester.groups.filter(pk__in=self.requester_groups.values("pk"))
        )
        return Agent.objects.filter(named, pk=self.pk).exists()

    @staticmethod
    def list_names(agent: str, person: str) -> Q:
        """Return the check of ``may_act_for()`` for each row of a query.

        ``agent`` and ``person`` name the field or annotation of the row that
        holds the agent and the user. The condition is true when the list of
        that agent names that user, as a person or through one of their groups.
        It is part of the statement of the query, so a caller that reads many
        rows adds no query for each row; like ``may_act_for()``, it reads the
        persons and the groups in one statement, and locks nothing.
        """
        agents = Agent.objects.filter(pk=OuterRef(agent))
        groups = get_user_model()._default_manager.filter(pk=OuterRef(OuterRef(person)))
        return Q(Exists(agents.filter(requesters=OuterRef(person)))) | Q(
            Exists(agents.filter(requester_groups__in=groups.values("groups")))
        )

    def make_key(self) -> str:
        """Give the agent a new key, keep only its hash, and return the key.

        The old key stops at once, and so do the open calls of the agent
        (``save()`` refuses them, #266). The caller shows the key once and keeps
        it nowhere.
        """
        key = make_key()
        self.key_hash = key_hash(key)
        self.save(update_fields=["key_hash"])
        return key


class AgentSession(models.Model):
    """A session of an agent, as the gate names it.

    One row holds each pair of an agent and a session reference. The name
    ``Session`` is left to the sessions of Django.
    """

    agent = models.ForeignKey(
        Agent,
        on_delete=models.PROTECT,
        related_name="sessions",
        verbose_name=_("agent"),
    )
    # The session reference that the gate passes.
    reference = models.CharField(_("session reference"), max_length=255)
    created_at = models.DateTimeField(_("created at"), default=timezone.now)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("agent", "reference"),
                name="reststroke_one_session_per_agent_and_reference",
            ),
        )
        ordering = ("created_at", "pk")
        verbose_name = _("session")
        verbose_name_plural = _("sessions")

    def __str__(self) -> str:
        return f"#{self.pk}"


class AgentStateEntry(_AppendOnlyModel):
    """A record that an agent was stopped or restarted (#471).

    ``is_active`` is the new value of ``Agent.is_active``: false for a stop,
    true for a restart. Records are only added: the model refuses a change and
    a deletion, except in the purge. The record copies the name of the agent, so it stays readable
    when the agent is deleted (the link empties). PROTECT keeps the records
    when a user is deleted. ``actor`` is never empty, because a person always
    acts. The addition of an agent, a save that keeps the flag, the page of a
    new key and a save in code write no record.
    """

    created_at = models.DateTimeField(_("time"), default=timezone.now)
    agent = models.ForeignKey(
        Agent,
        on_delete=models.SET_NULL,
        null=True,
        related_name="state_entries",
        verbose_name=_("agent"),
    )
    agent_name = models.CharField(_("agent name"), max_length=255)
    is_active = models.BooleanField(_("active"))
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reststroke_agent_state_entries",
        verbose_name=_("actor"),
    )

    class Meta:
        ordering = ("created_at", "pk")
        verbose_name = _("agent state entry")
        verbose_name_plural = _("agent state entries")

    def __str__(self) -> str:
        return f"#{self.pk}"
