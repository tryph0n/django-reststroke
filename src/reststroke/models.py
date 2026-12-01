"""The agents, their tools, sessions and calls, the decisions, the rights to decide and the audit.

The content fields of a call and of its decision (``Call.arguments``,
``requester_message``, ``justification``, ``evidence``, ``Decision.reason``)
accept their empty value, so that the removal of personal data (#83) can empty
them. No status, constraint or audit entry depends on them.

PostgreSQL refuses U+0000 in text and jsonb, and UTF-8 cannot encode a lone
surrogate: the code that saves text from the model or a tool handles them first.
"""

from collections.abc import Iterable
from typing import Any, ClassVar

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, router, transaction
from django.db.models import Exists
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from reststroke.statuses import (
    CALL_TRANSITIONS,
    CallStatus,
    Transitions,
    check_transition,
)
from reststroke.utils.declaration import declaration_errors
from reststroke.utils.fingerprint import compute_fingerprint, tool_fingerprint
from reststroke.utils.keys import key_hash, make_key


class _StatusModel(models.Model):
    """A model whose status changes only as its ``transitions`` allow.

    The check runs at each save that writes the status, against the status
    stored in the database. The bulk operations (``QuerySet.update``,
    ``bulk_create``, ``bulk_update``) skip it, as they skip ``save()``. The
    check does not lock the row: a caller that decides a status locks the row
    first (for example with ``select_for_update``) or uses a conditional update.
    """

    transitions: ClassVar[Transitions]

    class Meta:
        abstract = True

    def save(self, **kwargs: Any) -> None:
        """Save the row, or raise ``TransitionNotAllowed``."""
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            update_fields = kwargs["update_fields"] = frozenset(update_fields)
        if update_fields is None or "status" in update_fields:
            old = self._stored_status(kwargs.get("using"))
            check_transition(self.transitions, old, self.status)
        super().save(**kwargs)

    def _stored_status(self, using: str | None) -> str | None:
        # Not _state.adding: a new instance with the primary key of a row
        # updates that row.
        if self.pk is None:
            return None
        using = using or router.db_for_write(type(self), instance=self)
        rows = type(self)._base_manager.using(using).filter(pk=self.pk)
        return rows.values_list("status", flat=True).first()


class AppendOnlyError(Exception):
    """Raised when code tries to change or delete an audit row."""


class _AppendOnlyQuerySet(models.QuerySet):
    """A queryset that adds rows and refuses every change and deletion."""

    def update(self, **kwargs: Any) -> int:
        """Refuse the change."""
        raise AppendOnlyError(f"{self.model.__name__} rows cannot be changed.")

    def delete(self) -> tuple[int, dict[str, int]]:
        """Refuse the deletion."""
        raise AppendOnlyError(f"{self.model.__name__} rows cannot be deleted.")

    def bulk_update(self, *args: Any, **kwargs: Any) -> int:
        """Refuse the change."""
        raise AppendOnlyError(f"{self.model.__name__} rows cannot be changed.")

    def bulk_create(self, *args: Any, **kwargs: Any) -> list[Any]:
        """Add the rows, but refuse an insert that updates a row on conflict."""
        if kwargs.get("update_conflicts"):
            raise AppendOnlyError(f"{self.model.__name__} rows cannot be changed.")
        return super().bulk_create(*args, **kwargs)


class _AppendOnlyModel(models.Model):
    """A row of the audit: added once, never changed or deleted.

    ``save()`` only inserts and ``delete()`` is refused, and the manager
    refuses ``update``, ``delete``, ``bulk_update`` and ``bulk_create`` with
    ``update_conflicts``. The admin "delete" action calls none of these, so the
    admins of these models give no change or delete permission. Raw SQL is not
    covered. The ``SET_NULL`` of a deleted tool bypasses the manager: it stays
    allowed.
    """

    objects = _AppendOnlyQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, **kwargs: Any) -> None:
        """Insert the row, or raise ``AppendOnlyError`` for a row that exists."""
        if not self._state.adding:
            raise AppendOnlyError(f"{type(self).__name__} rows cannot be changed.")
        # A new instance with the pk of a row would otherwise update that row.
        kwargs["force_insert"] = True
        super().save(**kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        """Refuse the deletion."""
        raise AppendOnlyError(f"{type(self).__name__} rows cannot be deleted.")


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
        """
        from reststroke.arrivals import AGENT_DISABLED, AGENT_KEY_CHANGED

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
        open_calls = Call.objects.select_for_update().filter(
            agent=self, status__in=(CallStatus.PENDING, CallStatus.ACCEPTED)
        )
        if requester_ids is not None:
            open_calls = open_calls.filter(requester__in=requester_ids)
        for call in open_calls:
            AuditEntry.objects.create(
                call=call,
                old_status=call.status,
                new_status=CallStatus.REFUSED,
                reason_code=code,
                fingerprint=call.compute_fingerprint(),
            )
            call.status = CallStatus.REFUSED
            call.save(update_fields=["status"])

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


class Tool(models.Model):
    """A tool that an agent can call, known by its server and its name.

    ``sends_data_out`` marks a tool that can send data out: no "accept" rule
    applies to it (#132).

    A tool is "to review" (``to_review``) until a person reviews its current
    definition: its server, its name, its declaration and the definition that
    the gate reported. Any change of one of them makes it to review again, also
    a change back to a reviewed value. While it is to review, no "accept" rule
    applies to it (#187).
    """

    server = models.CharField(_("server"), max_length=255)
    name = models.CharField(_("name"), max_length=255)
    # The declared arguments, in the shape that utils/declaration.py describes
    # (#177). An empty declaration is a tool with no argument.
    arguments = models.JSONField(
        _("declaration of the arguments"), default=dict, blank=True
    )
    sends_data_out = models.BooleanField(
        _("sends data out"),
        default=True,
        help_text=_(
            'A call to a marked tool never passes by an "accept" rule: a person '
            'decides it, unless a "refuse" rule refuses it.'
        ),
    )
    created_at = models.DateTimeField(_("created at"), default=timezone.now)
    # What the tool server serves for the tool, as the gate last reported it,
    # without the name: its description, its schemas and its annotations, which
    # stay untrusted. Empty until the gate reports the tool, and after a refused
    # report of its server (definitions.forget_definitions(), #291).
    definition = models.JSONField(
        _("definition served"), default=dict, blank=True, editable=False
    )
    # The fingerprint (tool_fingerprint()) of the definition that a person
    # reviewed; empty when nobody did, since the definition changed, or since a
    # refused report of its server (#291).
    reviewed_fingerprint = models.CharField(
        _("reviewed fingerprint"), max_length=64, blank=True, editable=False
    )

    # The fields that only their own services write, under a row lock.
    _GUARDED_FIELDS = frozenset({"definition", "reviewed_fingerprint"})

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("server", "name"),
                name="reststroke_one_tool_per_server_and_name",
            ),
        )
        ordering = ("created_at", "pk")
        verbose_name = _("tool")
        verbose_name_plural = _("tools")

    def __str__(self) -> str:
        return f"{self.server}/{self.name}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        """Save the tool, or raise ``ValidationError`` on a broken declaration.

        A save that writes the declaration checks it, so code that saves a tool
        gets the same refusal as a person in the admin. When the definition
        differs from the reviewed one, the save empties the reviewed
        fingerprint: the tool stays to review until a person reviews it again.
        A save of a stored tool writes the served definition and the reviewed
        fingerprint only when ``update_fields`` names them, or to empty the
        fingerprint, so a tool read before a report of the gate does not bring
        back an older definition. ``QuerySet.update`` skips this method, as it
        skips every ``save()``.
        """
        fields = kwargs.get("update_fields")
        if fields is None or "arguments" in fields:
            self.clean()
        written = set(fields) if fields is not None else None
        if written is None and not self._state.adding:
            written = {
                field.name
                for field in self._meta.concrete_fields
                if not field.primary_key and field.name not in self._GUARDED_FIELDS
            }
        if self.reviewed_fingerprint and self.to_review:
            self.reviewed_fingerprint = ""
            if written is not None:
                written.add("reviewed_fingerprint")
        if written is not None:
            kwargs["update_fields"] = written
        super().save(*args, **kwargs)

    def definition_view(self) -> dict[str, Any]:
        """Return what a person reviews: the four parts of the fingerprint."""
        return {
            "server": self.server,
            "name": self.name,
            "declaration": self.arguments,
            "definition": self.definition,
        }

    def definition_fingerprint(self) -> str:
        """Return the fingerprint of the current definition of the tool."""
        return tool_fingerprint(
            server=self.server,
            name=self.name,
            declaration=self.arguments,
            definition=self.definition,
        )

    @property
    def to_review(self) -> bool:
        """Whether no person reviewed the current definition of the tool."""
        return self.reviewed_fingerprint != self.definition_fingerprint()

    def clean(self) -> None:
        """Refuse a broken declaration of the arguments, with what breaks it."""
        errors = declaration_errors(self.arguments)
        if errors:
            raise ValidationError({"arguments": errors})


class ToolMarkEntry(_AppendOnlyModel):
    """An entry that records who set or removed the mark "sends data out" (#132).

    Entries are only added: the model refuses a change and a deletion.
    The entry copies the names of the tool, so it stays readable
    when the tool is deleted (the tool link empties). PROTECT keeps the
    entries when a user is deleted.
    """

    created_at = models.DateTimeField(_("time"), default=timezone.now)
    tool = models.ForeignKey(
        Tool,
        on_delete=models.SET_NULL,
        null=True,
        related_name="mark_entries",
        verbose_name=_("tool"),
    )
    server_name = models.CharField(_("server"), max_length=255)
    tool_name = models.CharField(_("name"), max_length=255)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reststroke_tool_mark_entries",
        verbose_name=_("actor"),
    )
    # The new value: true when the mark is set, false when it is removed.
    sends_data_out = models.BooleanField(_("sends data out"))

    class Meta:
        ordering = ("created_at", "pk")
        verbose_name = _("tool mark entry")
        verbose_name_plural = _("tool mark entries")

    def __str__(self) -> str:
        return f"#{self.pk}"


class ToolReview(_AppendOnlyModel):
    """A record of who reviewed which definition of a tool, and when (#188).

    Records are only added: the model refuses a change and a deletion. The
    record copies the names of the tool and the definition that the person
    saw (``seen``), so it stays readable when the tool is deleted (the tool
    link empties) and the next review can show what changed since. PROTECT
    keeps the records when a user is deleted.
    """

    created_at = models.DateTimeField(_("time"), default=timezone.now)
    tool = models.ForeignKey(
        Tool,
        on_delete=models.SET_NULL,
        null=True,
        related_name="reviews",
        verbose_name=_("tool"),
    )
    server_name = models.CharField(_("server"), max_length=255)
    tool_name = models.CharField(_("name"), max_length=255)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reststroke_tool_reviews",
        verbose_name=_("person who reviewed"),
    )
    # The fingerprint (tool_fingerprint()) of the reviewed definition.
    fingerprint = models.CharField(_("fingerprint"), max_length=64)
    # The reviewed definition: server, name, declaration and served definition.
    seen = models.JSONField(_("definition seen"), default=dict)

    class Meta:
        ordering = ("created_at", "pk")
        verbose_name = _("tool review")
        verbose_name_plural = _("tool reviews")

    def __str__(self) -> str:
        return f"#{self.pk}"


class AgentSession(models.Model):
    """A session of an agent, as the gate names it.

    The name ``Session`` is left to the sessions of Django.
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


class Call(_StatusModel):
    """A call that an agent makes to a tool for its requester.

    ``tool_name`` and ``server_name`` are copies taken when the call arrives:
    a call whose tool is removed stays readable, and its fingerprint keeps the
    same input (#25).
    """

    class RightsClass(models.TextChoices):
        WITHIN = "within_rights", _("Within the rights of the requester")
        ABOVE = "above_rights", _("Above the rights of the requester")

    class Outcome(models.TextChoices):
        SUCCEEDED = "succeeded", pgettext_lazy("call outcome", "Succeeded")
        FAILED = "failed", pgettext_lazy("call outcome", "Failed")
        UNKNOWN = "unknown", pgettext_lazy("call outcome", "Unknown")

    agent = models.ForeignKey(
        Agent,
        on_delete=models.PROTECT,
        related_name="calls",
        verbose_name=_("agent"),
    )
    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reststroke_calls",
        verbose_name=_("requester"),
    )
    tool = models.ForeignKey(
        Tool,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="calls",
        verbose_name=_("tool"),
    )
    tool_name = models.CharField(_("tool name"), max_length=255)
    server_name = models.CharField(_("server of the tool"), max_length=255)
    arguments = models.JSONField(_("arguments"), null=True, blank=True)
    requester_message = models.TextField(_("message from the requester"), blank=True)
    justification = models.TextField(_("justification"), blank=True)
    evidence = models.TextField(_("evidence"), blank=True)
    session = models.ForeignKey(
        AgentSession,
        on_delete=models.PROTECT,
        related_name="calls",
        verbose_name=_("session"),
    )
    origin_reference = models.CharField(_("origin reference"), max_length=255)
    # Set once at arrival (#179). Empty for a call refused before it is classed.
    rights_class = models.CharField(
        _("class of the call"), max_length=16, choices=RightsClass, blank=True
    )
    status = models.CharField(
        _("status"), max_length=32, choices=CallStatus, default=CallStatus.PENDING
    )
    # Empty until a forwarded call gets its outcome, once (#185): "succeeded" or
    # "failed" (a tool error) as the gate reports it, or "unknown" when no
    # report comes within the delay (``reststroke.outcomes``).
    outcome = models.CharField(_("outcome"), max_length=16, choices=Outcome, blank=True)
    # Set at arrival for a call that waits for a person (#183), or by the forward
    # for a call that a rule accepted and that waits again after a change (#211).
    # Empty when the call waits for no decision: refused at entry, or answered
    # at once by a rule.
    deadline = models.DateTimeField(_("deadline"), null=True, blank=True)
    # The SHA-256 hex computed when the call arrives.
    fingerprint = models.CharField(_("fingerprint"), max_length=64, blank=True)
    created_at = models.DateTimeField(_("arrived at"), default=timezone.now)

    transitions = CALL_TRANSITIONS

    class Meta:
        ordering = ("created_at", "pk")
        verbose_name = _("call")
        verbose_name_plural = _("calls")

    def __str__(self) -> str:
        return f"{self.server_name}/{self.tool_name} #{self.pk}"

    def compute_fingerprint(self) -> str:
        """Return the fingerprint of the stored values that the person sees."""
        return compute_fingerprint(
            tool=self.tool_name,
            server=self.server_name,
            arguments=self.arguments,
            requester=str(self.requester_id),
            message=self.requester_message,
            justification=self.justification,
            evidence=self.evidence,
            deadline=self.deadline,
        )

    def deadline_passed(self) -> bool:
        """Return whether the call has a deadline and it is now or in the past."""
        return self.deadline is not None and self.deadline <= timezone.now()


class Decision(models.Model):
    """A decision on a call, by a rule or by a person.

    A call can have several decisions: after a change, an accepted call goes
    back to waiting and gets a new decision (#32). The fingerprint of an
    acceptance is the one of the call as accepted; a refusal leaves it empty.
    """

    class Outcome(models.TextChoices):
        ACCEPTED = "accepted", pgettext_lazy("decision", "Accepted")
        REFUSED = "refused", pgettext_lazy("decision", "Refused")

    call = models.ForeignKey(
        Call,
        on_delete=models.PROTECT,
        related_name="decisions",
        verbose_name=_("call"),
    )
    outcome = models.CharField(_("decision"), max_length=16, choices=Outcome)
    rule = models.CharField(_("rule"), max_length=255, blank=True)
    rule_version = models.PositiveIntegerField(_("rule version"), null=True, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reststroke_decisions",
        verbose_name=_("person who decided"),
    )
    reason = models.TextField(_("reason"), blank=True)
    decided_at = models.DateTimeField(_("decided at"), default=timezone.now)
    fingerprint = models.CharField(_("accepted fingerprint"), max_length=64, blank=True)

    class Meta:
        constraints = (
            models.CheckConstraint(
                condition=(
                    (models.Q(rule="") & models.Q(decided_by__isnull=False))
                    | (~models.Q(rule="") & models.Q(decided_by__isnull=True))
                ),
                name="reststroke_decision_by_rule_or_person",
            ),
        )
        ordering = ("decided_at", "pk")
        verbose_name = _("decision")
        verbose_name_plural = _("decisions")

    def __str__(self) -> str:
        return f"{self.get_outcome_display()} #{self.call_id}"


class AuditEntry(_AppendOnlyModel):
    """An entry of the audit: the proof of a status change of a call, or of a refused decision.

    It is also the record of what a rule in observation would have given (#194).


    Entries are only added: the model refuses a change and a deletion.
    An entry cites a call and a user by reference and copies no
    content. PROTECT keeps the entries when a call or a user is deleted.
    """

    created_at = models.DateTimeField(_("time"), default=timezone.now)
    call = models.ForeignKey(
        Call,
        on_delete=models.PROTECT,
        related_name="audit_entries",
        verbose_name=_("call"),
    )
    # Empty when a rule or reststroke acts.
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reststroke_audit_entries",
        verbose_name=_("actor"),
    )
    rule = models.CharField(_("rule"), max_length=255, blank=True)
    # The version of the rule that decided or observed the call (#194), None when no version is known.
    rule_version = models.PositiveIntegerField(_("rule version"), null=True, blank=True)
    # Empty for a new call.
    old_status = models.CharField(_("old status"), max_length=32, blank=True)
    new_status = models.CharField(_("new status"), max_length=32)
    # A code, never a free text.
    reason_code = models.CharField(_("reason code"), max_length=64, blank=True)
    fingerprint = models.CharField(_("fingerprint"), max_length=64, blank=True)

    class Meta:
        ordering = ("created_at", "pk")
        verbose_name = _("audit entry")
        verbose_name_plural = _("audit entries")

    def __str__(self) -> str:
        return f"#{self.pk}"


class DecisionRight(models.Model):
    """The right of the members of a group to decide the calls to a tool.

    One row per tool and group. The tool row gives the server, because a tool
    is one server and one name. More metadata of a right come later as new
    fields on this row. ``RuleRight`` (the right to write rules) has the same
    form, and so do ``CallRight`` and the right of an agent to a tool (T2.1).
    """

    tool = models.ForeignKey(
        Tool,
        on_delete=models.CASCADE,
        related_name="decision_rights",
        verbose_name=_("tool"),
    )
    group = models.ForeignKey(
        "auth.Group",
        on_delete=models.CASCADE,
        related_name="reststroke_decision_rights",
        verbose_name=_("group"),
    )
    created_at = models.DateTimeField(_("created at"), default=timezone.now)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("tool", "group"),
                name="reststroke_one_decision_right_per_tool_and_group",
            ),
        )
        ordering = ("created_at", "pk")
        verbose_name = _("right to decide")
        verbose_name_plural = _("rights to decide")

    def __str__(self) -> str:
        return f"{self.group.name}: {self.tool}"


class RuleRight(models.Model):
    """The right of the members of a group to write the rules on a tool.

    It has the form of ``DecisionRight``: one row per tool and group.
    """

    tool = models.ForeignKey(
        Tool,
        on_delete=models.CASCADE,
        related_name="rule_rights",
        verbose_name=_("tool"),
    )
    group = models.ForeignKey(
        "auth.Group",
        on_delete=models.CASCADE,
        related_name="reststroke_rule_rights",
        verbose_name=_("group"),
    )
    created_at = models.DateTimeField(_("created at"), default=timezone.now)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("tool", "group"),
                name="reststroke_one_rule_right_per_tool_and_group",
            ),
        )
        ordering = ("created_at", "pk")
        verbose_name = _("right to write rules")
        verbose_name_plural = _("rights to write rules")

    def __str__(self) -> str:
        return f"{self.group.name}: {self.tool}"


class CallRight(models.Model):
    """The right of the members of a group to make calls to a tool (#179).

    It has the form of ``DecisionRight``: one row per tool and group. The right
    to decide the calls to a tool includes this right, so a group that decides a
    tool needs no row here.
    """

    tool = models.ForeignKey(
        Tool,
        on_delete=models.CASCADE,
        related_name="call_rights",
        verbose_name=_("tool"),
    )
    group = models.ForeignKey(
        "auth.Group",
        on_delete=models.CASCADE,
        related_name="reststroke_call_rights",
        verbose_name=_("group"),
    )
    created_at = models.DateTimeField(_("created at"), default=timezone.now)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("tool", "group"),
                name="reststroke_one_call_right_per_tool_and_group",
            ),
        )
        ordering = ("created_at", "pk")
        verbose_name = _("right to make calls")
        verbose_name_plural = _("rights to make calls")

    def __str__(self) -> str:
        return f"{self.group.name}: {self.tool}"


class AgentToolRight(models.Model):
    """The right of an agent to call a tool (#180).

    One row per agent and tool. A call from an agent with no row for the tool
    that it names can still pass by an "accept" rule, and then its audit entry
    says that the agent had no right to the tool.
    """

    agent = models.ForeignKey(
        Agent,
        on_delete=models.CASCADE,
        related_name="tool_rights",
        verbose_name=_("agent"),
    )
    tool = models.ForeignKey(
        Tool,
        on_delete=models.CASCADE,
        related_name="agent_rights",
        verbose_name=_("tool"),
    )
    created_at = models.DateTimeField(_("created at"), default=timezone.now)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("agent", "tool"),
                name="reststroke_one_agent_right_per_agent_and_tool",
            ),
        )
        ordering = ("created_at", "pk")
        verbose_name = _("right of an agent to a tool")
        verbose_name_plural = _("rights of the agents to the tools")

    def __str__(self) -> str:
        return f"{self.agent.name}: {self.tool}"


class OwnCallRight(models.Model):
    """The right of the members of a group to decide their own calls to a tool (#179).

    A tool with no row here reserves nothing: a requester who may decide the
    calls to the tool decides their own. A tool with at least one row reserves
    the decision of one's own call to the groups of these rows.
    """

    tool = models.ForeignKey(
        Tool,
        on_delete=models.CASCADE,
        related_name="own_call_rights",
        verbose_name=_("tool"),
    )
    group = models.ForeignKey(
        "auth.Group",
        on_delete=models.CASCADE,
        related_name="reststroke_own_call_rights",
        verbose_name=_("group"),
    )
    created_at = models.DateTimeField(_("created at"), default=timezone.now)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("tool", "group"),
                name="reststroke_one_own_call_right_per_tool_and_group",
            ),
        )
        ordering = ("created_at", "pk")
        verbose_name = _("right to decide one's own calls")
        verbose_name_plural = _("rights to decide one's own calls")

    def __str__(self) -> str:
        return f"{self.group.name}: {self.tool}"


class Rule(models.Model):
    """A rule that answers the calls to one tool with no person.

    "accept" gives "yes", "refuse" gives "no" and "ask" leaves the call to a
    person. An empty argument covers every call to the tool. Else the rule
    covers the calls whose argument has this name and exactly this text. An
    "accept" rule may have a daily budget: past it, each call waits for a
    person. A rule may have a start date and an end date (#193): outside them
    it has no effect. Both dates are included, and a day is a day of the
    default time zone (``TIME_ZONE``), as for the daily budget. A rule in
    "observation" mode (#194) changes the answer to no call: the audit records
    what it would have given for each call that it matches.

    A rule holds two texts (#133). The text in force (``effect``, ``argument``,
    ``value``, ``daily_budget``, ``start_date``, ``end_date``, ``mode``) is
    the only one that decides calls; a rule never activated has an empty
    ``effect`` and decides nothing. ``version`` is the number of the text in
    force (#192): 0 before the first activation. The waiting text (the
    ``proposed_`` fields) is what the admin writes, and ``proposed_by`` is the
    person who wrote it, or None when nothing waits. Only
    ``activations.activate_rule()`` writes the text in force.
    """

    class Effect(models.TextChoices):
        ACCEPT = "accept", pgettext_lazy("rule", "Accept")
        REFUSE = "refuse", pgettext_lazy("rule", "Refuse")
        ASK = "ask", pgettext_lazy("rule", "Ask a person")

    class Mode(models.TextChoices):
        ACTIVE = "active", pgettext_lazy("rule", "Active")
        OBSERVATION = "observation", pgettext_lazy("rule", "Observation")

    tool = models.ForeignKey(
        Tool,
        on_delete=models.CASCADE,
        related_name="rules",
        verbose_name=_("tool"),
    )
    effect = models.CharField(
        _("effect in force"),
        max_length=16,
        choices=Effect.choices,
        blank=True,
        default="",
        editable=False,
    )
    argument = models.CharField(
        _("argument name in force"),
        max_length=255,
        blank=True,
        editable=False,
    )
    value = models.CharField(
        _("argument value in force"),
        max_length=255,
        blank=True,
        editable=False,
    )
    daily_budget = models.PositiveIntegerField(
        _("daily budget in force"),
        null=True,
        blank=True,
        editable=False,
    )
    start_date = models.DateField(
        _("start date in force"), null=True, blank=True, editable=False
    )
    end_date = models.DateField(
        _("end date in force"), null=True, blank=True, editable=False
    )
    mode = models.CharField(
        _("mode in force"),
        max_length=16,
        choices=Mode.choices,
        default=Mode.ACTIVE,
        editable=False,
    )
    version = models.PositiveIntegerField(
        _("version in force"), default=0, editable=False
    )
    proposed_effect = models.CharField(
        _("effect"), max_length=16, choices=Effect.choices
    )
    proposed_argument = models.CharField(
        _("argument name"),
        max_length=255,
        blank=True,
        help_text=_("Leave empty for a rule on every call to the tool."),
    )
    proposed_value = models.CharField(
        _("argument value"),
        max_length=255,
        blank=True,
        help_text=_("The rule covers a call whose argument is this exact text."),
    )
    proposed_daily_budget = models.PositiveIntegerField(
        _("daily budget"),
        null=True,
        blank=True,
        help_text=_(
            "Leave empty for no limit. Past this number of calls accepted by this "
            "rule since midnight (time zone of the host), each call waits for a "
            "person."
        ),
    )
    proposed_start_date = models.DateField(
        _("start date"),
        null=True,
        blank=True,
        help_text=_(
            "Leave empty for no start. The rule has no effect before this day. "
            "The day is a day of the time zone of the host, and it is included."
        ),
    )
    proposed_end_date = models.DateField(
        _("end date"),
        null=True,
        blank=True,
        help_text=_(
            "Leave empty for no end. The rule has no effect after this day. "
            "The day is a day of the time zone of the host, and it is included."
        ),
    )
    proposed_mode = models.CharField(
        _("mode"),
        max_length=16,
        choices=Mode.choices,
        default=Mode.ACTIVE,
        help_text=_(
            "In observation, the rule changes the answer to no call: the audit "
            "records what it would have given."
        ),
    )
    proposed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        editable=False,
        related_name="reststroke_proposed_rules",
        verbose_name=_("author of the waiting text"),
    )
    created_at = models.DateTimeField(_("created at"), default=timezone.now)

    class Meta:
        ordering = ("created_at", "pk")
        verbose_name = _("rule")
        verbose_name_plural = _("rules")

    def __str__(self) -> str:
        effect = self.effect or self.proposed_effect
        return f"{dict(Rule.Effect.choices).get(effect, '')}: {self.tool}"

    @property
    def state(self) -> str:
        """Return the state of the rule, as a translated label."""
        if not self.effect:
            return _("Waits for activation")
        if self.proposed_by_id is not None:
            return _("Active, a change waits")
        return _("Active")

    def clean(self) -> None:
        """Refuse a waiting value with no argument name, "accept" on a marked tool.

        Also refuse a waiting daily budget on a rule that does not accept, and
        a waiting end date before the waiting start date.
        """
        errors = {}
        if self.proposed_value and not self.proposed_argument:
            errors["proposed_value"] = _("A value needs the name of an argument.")
        if (
            self.proposed_effect == Rule.Effect.ACCEPT
            and self.tool_id is not None
            and self.tool.sends_data_out
        ):
            errors["proposed_effect"] = _(
                'A tool marked "sends data out" cannot have an "accept" rule.'
            )
        if (
            self.proposed_daily_budget is not None
            and self.proposed_effect != Rule.Effect.ACCEPT
        ):
            errors["proposed_daily_budget"] = _(
                'Only an "accept" rule has a daily budget.'
            )
        if (
            self.proposed_start_date is not None
            and self.proposed_end_date is not None
            and self.proposed_end_date < self.proposed_start_date
        ):
            errors["proposed_end_date"] = _(
                "The end date cannot be before the start date."
            )
        if errors:
            raise ValidationError(errors)


class RuleActivation(_AppendOnlyModel):
    """A record of who activated the waiting text of a rule (#133).

    Records are only added: the model refuses a change and a deletion. A
    record cites the rule by its pk as text, as an audit entry
    does, and copies no rule text. PROTECT keeps the records when a user is
    deleted. ``by_superuser_alone`` is true when a superuser activated the text
    that they wrote themselves; the constraint ties it to the actor and the
    author.
    """

    created_at = models.DateTimeField(_("time"), default=timezone.now)
    rule = models.CharField(_("rule"), max_length=255)
    rule_version = models.PositiveIntegerField(_("rule version"), null=True, blank=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reststroke_rule_activations",
        verbose_name=_("person who activated"),
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reststroke_activated_rule_texts",
        verbose_name=_("author of the text"),
    )
    by_superuser_alone = models.BooleanField(_("activated by a superuser alone"))

    class Meta:
        constraints = (
            models.CheckConstraint(
                condition=models.Q(by_superuser_alone=True, actor=models.F("author"))
                | (
                    models.Q(by_superuser_alone=False)
                    & ~models.Q(actor=models.F("author"))
                ),
                name="reststroke_activation_alone_means_actor_is_author",
            ),
        )
        ordering = ("created_at", "pk")
        verbose_name = _("rule activation")
        verbose_name_plural = _("rule activations")

    def __str__(self) -> str:
        return f"#{self.pk}"


class RuleVersion(_AppendOnlyModel):
    """A text of a rule that was in force: one version, kept for the audit (#192).

    Versions are only added: the model refuses a change and a deletion, as the
    audit does. ``activations.activate_rule()`` adds one at each activation. A
    version cites its rule by the pk as text, with no foreign key, so it stays
    when a writer deletes the rule: an audit entry may cite it. ``author`` is
    the person who wrote the text; PROTECT keeps the version when a user is
    deleted. A rule that was in force before the versions came has a first
    version with no author when no activation record names one.
    """

    created_at = models.DateTimeField(_("time"), default=timezone.now)
    rule = models.CharField(_("rule"), max_length=255)
    number = models.PositiveIntegerField(_("version"))
    effect = models.CharField(_("effect"), max_length=16, choices=Rule.Effect.choices)
    argument = models.CharField(_("argument name"), max_length=255, blank=True)
    value = models.CharField(_("argument value"), max_length=255, blank=True)
    daily_budget = models.PositiveIntegerField(_("daily budget"), null=True, blank=True)
    start_date = models.DateField(_("start date"), null=True, blank=True)
    end_date = models.DateField(_("end date"), null=True, blank=True)
    mode = models.CharField(
        _("mode"), max_length=16, choices=Rule.Mode.choices, default=Rule.Mode.ACTIVE
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        related_name="reststroke_rule_versions",
        verbose_name=_("author of the text"),
    )

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("rule", "number"), name="reststroke_one_row_per_rule_version"
            ),
        )
        ordering = ("rule", "number")
        verbose_name = _("rule version")
        verbose_name_plural = _("rule versions")

    def __str__(self) -> str:
        return f"{self.rule}.{self.number}"
