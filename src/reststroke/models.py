"""The runs of the agents, their requests, the decisions and the audit.

The content of a run and of its requests (parameters, snapshot, texts of the
agent, result, state of the agent, message of the requester, reason of a
rejection, error traces) can be emptied once the run is in a final state. Each
of these fields accepts its empty value, and no status, constraint or audit
entry depends on it.

PostgreSQL refuses U+0000 in text and jsonb, and UTF-8 cannot encode a lone
surrogate: the code that saves text from the model or a tool handles them first.
"""

from typing import Any, ClassVar
from uuid import uuid4

from django.conf import settings
from django.db import models, router
from django.utils.translation import gettext_lazy as _

from reststroke.statuses import (
    REQUEST_TRANSITIONS,
    RUN_TRANSITIONS,
    RequestStatus,
    RunStatus,
    Transitions,
    check_transition,
)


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


class AgentRun(_StatusModel):
    """A run of an agent for its requester, turn after turn.

    A turn is the deferred calls that the agent proposes, at its first run or
    at a resume, before its pause. All the calls of a turn are proposed, and
    the state of the agent is stored, in a single transaction, which closes
    the turn: the run leaves "running". The fields of the turn describe the
    current turn, and its retry count goes back to zero at each turn.
    """

    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reststroke_runs",
        verbose_name=_("requester"),
    )
    # A name that the core maps to the adapter, never a code path.
    adapter = models.CharField(_("adapter"), max_length=100)
    model_name = models.CharField(_("model used"), max_length=255, blank=True)
    status = models.CharField(
        _("status"), max_length=32, choices=RunStatus, default=RunStatus.QUEUED
    )
    requester_message = models.TextField(_("message from the requester"), blank=True)
    # The adapter writes it as JSON text: text accepts the escape \u0000 that
    # JSON gives to U+0000, but jsonb refuses it (ADR 001).
    state = models.TextField(_("state of the agent"), blank=True)
    # The adapter writes them.
    usage_by_turn = models.JSONField(_("usage of each turn"), default=list, blank=True)
    usage_total = models.JSONField(_("usage of the run"), default=dict, blank=True)
    error_trace = models.TextField(_("error trace"), blank=True)
    turn = models.PositiveIntegerField(_("turn"), default=1)
    enqueued_at = models.DateTimeField(
        _("last enqueue of the turn"), null=True, blank=True
    )
    started_at = models.DateTimeField(_("start of the turn"), null=True, blank=True)
    retry_count = models.PositiveSmallIntegerField(_("retries of the turn"), default=0)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    transitions = RUN_TRANSITIONS

    class Meta:
        ordering = ("created_at", "pk")
        verbose_name = _("agent run")
        verbose_name_plural = _("agent runs")

    def __str__(self) -> str:
        return f"{self.adapter} #{self.pk}"


class ProposedAction(_StatusModel):
    """A request: an action that an agent proposes for its requester.

    The target is the label of its model and its primary key, as text, with
    no foreign key: the request stays identifiable without the row of its
    target and without the row of its content type.
    """

    class RightsClass(models.TextChoices):
        WITHIN = "within_rights", _("Within the rights of the requester")
        ABOVE = "above_rights", _("Above the rights of the requester")

    # Created at the proposal, unique across databases, and never reused: the
    # host passes it to the external services, so that they can refuse a
    # duplicate.
    uuid = models.UUIDField(
        _("stable identifier"), default=uuid4, unique=True, editable=False
    )
    # No index of its own: the index of the unique constraint in Meta starts
    # with the run, so it serves the queries by run.
    run = models.ForeignKey(
        AgentRun,
        on_delete=models.PROTECT,
        db_index=False,
        related_name="requests",
        verbose_name=_("run"),
    )
    turn = models.PositiveIntegerField(_("turn"))
    # It comes from the model. Some providers use an ID again in the next
    # turn, so it is unique only within a turn of the run.
    tool_call_id = models.CharField(_("tool call ID"), max_length=255)
    action = models.CharField(_("action"), max_length=100)
    # The label of the model of the target, as apps.get_model() reads it, and
    # its primary key. Both are empty when the proposal is refused before the
    # target is known.
    target_model = models.CharField(_("target model"), max_length=255, blank=True)
    target_id = models.TextField(_("target key"), blank=True)
    parameters = models.JSONField(_("parameters"), null=True, blank=True)
    snapshot = models.JSONField(_("snapshot of the target"), null=True, blank=True)
    justification = models.TextField(_("justification"), blank=True)
    evidence = models.TextField(_("evidence"), blank=True)
    fingerprint = models.CharField(_("fingerprint"), max_length=64, blank=True)
    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reststroke_requests",
        verbose_name=_("requester"),
    )
    # Set at the proposal, then not changed: a request within the rights of
    # the requester never passes to another person. Empty for a request
    # refused at proposal.
    rights_class = models.CharField(
        _("class of the request"), max_length=16, choices=RightsClass, blank=True
    )
    status = models.CharField(
        _("status"),
        max_length=32,
        choices=RequestStatus,
        default=RequestStatus.PENDING,
    )
    # Can be empty for a request refused at proposal, which waits for no
    # decision.
    deadline = models.DateTimeField(_("deadline"), null=True, blank=True)
    created_at = models.DateTimeField(_("proposed at"), auto_now_add=True)
    enqueued_at = models.DateTimeField(
        _("last enqueue of the execution"), null=True, blank=True
    )
    retry_count = models.PositiveSmallIntegerField(
        _("retries of the execution"), default=0
    )
    result = models.JSONField(_("result"), null=True, blank=True)
    error_trace = models.TextField(_("error trace"), blank=True)

    transitions = REQUEST_TRANSITIONS

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("run", "turn", "tool_call_id"),
                name="reststroke_one_request_per_tool_call",
            ),
        )
        ordering = ("created_at", "pk")
        verbose_name = _("request")
        verbose_name_plural = _("requests")

    def __str__(self) -> str:
        return f"{self.action} #{self.pk}"


class Approval(models.Model):
    """The decision on a request. A request has at most one decision."""

    class Decision(models.TextChoices):
        APPROVED = "approved", _("Approved")
        REJECTED = "rejected", _("Rejected")

    request = models.OneToOneField(
        ProposedAction,
        on_delete=models.PROTECT,
        related_name="approval",
        verbose_name=_("request"),
    )
    approver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reststroke_approvals",
        verbose_name=_("approver"),
    )
    decision = models.CharField(_("decision"), max_length=10, choices=Decision)
    reason = models.TextField(_("reason"), blank=True)
    decided_at = models.DateTimeField(_("decided at"), auto_now_add=True)
    fingerprint = models.CharField(_("approved fingerprint"), max_length=64, blank=True)

    class Meta:
        ordering = ("decided_at", "pk")
        verbose_name = _("decision")
        verbose_name_plural = _("decisions")

    def __str__(self) -> str:
        return f"{self.get_decision_display()} #{self.request_id}"


class AuditEntry(models.Model):
    """An entry of the audit: the proof of a status change or of a refusal.

    Entries are only added, by contract: the model does not refuse a change
    or a deletion. An entry copies no content of the request and no name or
    email of a user: it cites them by reference. ``old_status`` and
    ``new_status`` hold the status of the request when the entry cites a
    request, even if it also cites the run, else the status of the run.
    """

    created_at = models.DateTimeField(_("time"), auto_now_add=True)
    # Empty when reststroke acts by itself, for example at an expiry.
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reststroke_audit_entries",
        verbose_name=_("actor"),
    )
    request = models.ForeignKey(
        ProposedAction,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="audit_entries",
        verbose_name=_("request"),
    )
    run = models.ForeignKey(
        AgentRun,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="audit_entries",
        verbose_name=_("run"),
    )
    rule = models.CharField(_("rule"), max_length=255, blank=True)
    # Both are empty for a refused decision, which changes no status.
    old_status = models.CharField(_("old status"), max_length=32, blank=True)
    new_status = models.CharField(_("new status"), max_length=32, blank=True)
    # A code, never a free text.
    reason_code = models.CharField(_("reason code"), max_length=100, blank=True)
    fingerprint = models.CharField(_("fingerprint"), max_length=64, blank=True)

    class Meta:
        ordering = ("created_at", "pk")
        verbose_name = _("audit entry")
        verbose_name_plural = _("audit entries")

    def __str__(self) -> str:
        return f"#{self.pk}"
