import logging
import uuid
from collections.abc import Iterable
from typing import Any

from django.conf import settings
from django.db import models, transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from reststroke.models.agents import Agent, AgentSession
from reststroke.models.base import _AppendOnlyModel, _StatusModel
from reststroke.models.tools import KindOfWork, Tool
from reststroke.statuses import (
    CALL_TRANSITIONS,
    CallStatus,
)
from reststroke.utils.fingerprint import compute_fingerprint
from reststroke.utils.log_fields import (
    Event,
    log_fields,
)

logger = logging.getLogger("reststroke.transitions")


class Call(_StatusModel):
    """A call that an agent makes to a tool for its requester.

    ``tool_name`` and ``server_name`` are copies taken when the call arrives:
    a call whose tool is removed stays readable, and its fingerprint keeps the
    same input. ``tool`` is also empty for a call to an unknown tool whose
    requester is outside the list of the agent: the names keep what the call
    named (``reststroke.calls.arrivals.receive_call()``, step 3).
    """

    class RightsClass(models.TextChoices):
        WITHIN = "within_rights", _("Within the rights of the requester")
        ABOVE = "above_rights", _("Above the rights of the requester")

    class Outcome(models.TextChoices):
        SUCCEEDED = "succeeded", pgettext_lazy("call outcome", "Succeeded")
        FAILED = "failed", pgettext_lazy("call outcome", "Failed")
        UNKNOWN = "unknown", pgettext_lazy("call outcome", "Unknown")

    class RequesterProof(models.TextChoices):
        NAMED = "named", _("named by the agent")
        PROVEN = "proven", _("proven by a sign-in")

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
    # Written once at arrival, never changed. The fingerprint does not
    # cover it: it never changes after arrival, and a new input would change the
    # fingerprint of each call stored before.
    requester_proof = models.CharField(
        _("requester proof"),
        max_length=16,
        choices=RequesterProof,
        default=RequesterProof.NAMED,
    )
    # Set once when the call is stored, never changed. Random and unique,
    # so it does not come from the row number: a restore of the database gives
    # the row numbers again. The fingerprint does not cover it, for the reason
    # given for ``requester_proof``. The forward gives it to the gate, which
    # gives it to the tool, so that a tool can drop a call that it ran.
    stable_id = models.UUIDField(
        _("stable identifier"), default=uuid.uuid4, editable=False, unique=True
    )
    tool = models.ForeignKey(
        Tool,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="calls",
        verbose_name=_("tool"),
    )
    # Set once at arrival, never changed: the kind of the version that the
    # decision cites, else the kind of the tool, else none. The fingerprint does
    # not cover it, for the reason given for ``requester_proof``. ``PROTECT``
    # keeps a kind that a call has.
    kind = models.ForeignKey(
        KindOfWork,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="calls",
        verbose_name=_("kind of work"),
    )
    tool_name = models.CharField(_("tool name"), max_length=255)
    server_name = models.CharField(_("server of the tool"), max_length=255)
    arguments = models.JSONField(_("arguments"), null=True, blank=True)
    requester_message = models.TextField(_("message from the requester"), blank=True)
    justification = models.TextField(_("justification"), blank=True)
    evidence = models.TextField(_("quoted text"), blank=True)
    session = models.ForeignKey(
        AgentSession,
        on_delete=models.PROTECT,
        related_name="calls",
        verbose_name=_("session"),
    )
    origin_reference = models.CharField(_("origin reference"), max_length=255)
    # Set once at arrival. Empty for a call refused before it is classed.
    rights_class = models.CharField(
        _("class of the call"), max_length=16, choices=RightsClass, blank=True
    )
    status = models.CharField(
        _("decision"), max_length=32, choices=CallStatus, default=CallStatus.PENDING
    )
    # Empty until a forwarded call gets its outcome, once: "succeeded" or
    # "failed" (a tool error) as the gate reports it, or "unknown" when no
    # report comes within the delay (``reststroke.calls.outcomes``).
    outcome = models.CharField(
        _("result of the tool"), max_length=16, choices=Outcome, blank=True
    )
    # Set at arrival for a call that waits for a person, or by the forward
    # for a call that a rule accepted and that waits again after a change.
    # Empty when the call waits for no decision: refused at entry, or answered
    # at once by a rule.
    deadline = models.DateTimeField(_("deadline"), null=True, blank=True)
    # Empty until the reminder of the deadline is sent, once
    # (``reststroke.calls.expiries.send_reminders``). The fingerprint does not
    # cover it: a call that got its reminder is accepted with the fingerprint
    # that the person saw.
    reminded_at = models.DateTimeField(_("reminded at"), null=True, blank=True)
    # Set once at arrival, never changed (``call_requirements()``): the number of
    # distinct persons who must accept the call, and the sensitivity level
    # of the call, each with the rule and version that gave it. The number
    # is the one of the tool or the higher one of a rule; an empty
    # rule means the tool. The rule of the level is empty with level 0. The rules
    # do not count for a call refused before they run. A check of the persons who
    # decide the call reads ``requirements_now()``, which is never below these
    # values. A rule is cited by its pk as text, as an audit entry does.
    # The fingerprint does not cover these fields, for the reason given for
    # ``requester_proof``.
    approvals_needed = models.PositiveSmallIntegerField(
        _("approvals needed"), default=1
    )
    approvals_rule = models.CharField(
        _("rule of the approvals needed"), max_length=255, blank=True
    )
    approvals_rule_version = models.PositiveIntegerField(
        _("version of the rule of the approvals needed"), null=True, blank=True
    )
    level = models.PositiveSmallIntegerField(_("sensitivity level"), default=0)
    level_rule = models.CharField(_("rule of the level"), max_length=255, blank=True)
    level_rule_version = models.PositiveIntegerField(
        _("version of the rule of the level"), null=True, blank=True
    )
    # Set once at arrival, never changed: the version of each target of the
    # call, by name of the target argument, for a tool that
    # ``RESTSTROKE_TARGET_VERSION`` names, else empty. It holds no value of a
    # target, because the content of a call can be emptied. The forward
    # compares it with the versions that the host gives then. The fingerprint does
    # not cover it, for the reason given for ``requester_proof``.
    target_versions = models.JSONField(
        _("versions of the target records"), default=dict, blank=True
    )
    # The SHA-256 hex computed when the call arrives.
    fingerprint = models.CharField(_("fingerprint"), max_length=64, blank=True)
    created_at = models.DateTimeField(_("arrived at"), default=timezone.now)
    # Empty until the command ``empty_content`` empties the content of the call:
    # its arguments, message, justification and evidence, and the text that a
    # person wrote in each of its decisions (each reason keeps its code). The
    # mark tells a reader that an empty field was emptied, not sent empty. The
    # fingerprint does not cover it: a call is emptied only when final, so no
    # decision or forward computes the fingerprint again.
    content_emptied_at = models.DateTimeField(
        _("content emptied at"), null=True, blank=True
    )

    transitions = CALL_TRANSITIONS

    class Meta:
        constraints = (
            models.CheckConstraint(
                condition=models.Q(approvals_needed__gte=1),
                name="reststroke_call_approvals_needed_at_least_one",
            ),
        )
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

    def move_to(
        self,
        new_status: str,
        *,
        fingerprint: str,
        reason_code: str = "",
        actor: Any = None,
        person: Any = None,
        also: Iterable[str] = (),
    ) -> None:
        """Set the status, save the call and write the audit entry of the change.

        The entry holds the old and the new status, the reason code, the actor,
        the person whom the reason code is about and ``fingerprint``,
        which the caller computed under its row lock. The save writes ``also``
        with the status, for a caller that changes other fields in the same
        step. The caller keeps its transaction and its lock, so the entry and
        the status change stay or go together.
        """
        AuditEntry.objects.create(
            call=self,
            actor=actor,
            person=person,
            old_status=self.status,
            new_status=new_status,
            reason_code=reason_code,
            fingerprint=fingerprint,
        )
        self.status = new_status
        self.save(update_fields=["status", *also])

    def refuse(self, code: str, *, new_status: str = CallStatus.REFUSED) -> None:
        """Move the call to ``new_status`` with ``code``, and send ``call_refused``.

        The status is "refused", or "expired" for the expiry. No actor and no
        decision: no rule and no person decides it. The fingerprint is computed
        again, as the caller holds the row lock, and the signal goes after the
        commit (``send_call_refused()``).
        """
        from reststroke.signals import send_call_refused

        self.move_to(
            new_status, fingerprint=self.compute_fingerprint(), reason_code=code
        )
        send_call_refused(self, code)

    def deadline_passed(self) -> bool:
        """Return whether the call has a deadline and it is now or in the past."""
        return self.deadline is not None and self.deadline <= timezone.now()


class Decision(models.Model):
    """A decision on a call, by a rule or by a person.

    A call can have several decisions: after a change, an accepted call goes
    back to waiting and gets a new decision. The fingerprint of an
    acceptance is the one of the call as accepted; a refusal leaves it empty.

    The reason of a refusal by a person is in two fields. ``reason_code`` is the
    code that the agent gets; it is empty for a refusal stored before the codes
    existed. ``reason`` holds the details that the person wrote, which only the
    pages show. A refusal by a rule has its code in ``reason``.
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
    reason_code = models.CharField(_("reason code"), max_length=64, blank=True)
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
            models.CheckConstraint(
                condition=(
                    models.Q(reason_code="")
                    | models.Q(outcome="refused", rule="", decided_by__isnull=False)
                ),
                name="reststroke_decision_code_of_a_person",
            ),
        )
        ordering = ("decided_at", "pk")
        verbose_name = _("decision")
        verbose_name_plural = _("decisions")

    def __str__(self) -> str:
        return f"{self.get_outcome_display()} #{self.call_id}"


class AuditEntry(_AppendOnlyModel):
    """An entry of the audit: the proof of a status change of a call, or of a refused decision.

    It is also the record of what a rule in observation would have given,
    and of the outcome of a forwarded call: the status stays "forwarded" and
    the reason code names the outcome. It also keeps a fact about the rights of
    a step that the rights of a later day cannot give again: its status
    stays the one of the step, and its reason code says that only the superuser
    status allowed a check of the step (the right to make or to decide the
    call, or the sight of its targets), or that the requester had the right to
    make the call only from the right to decide (``reststroke.rights``).

    ``person`` names the person whom the check of the right to decide is about:
    the entries with ``NO_RIGHT_TO_DECIDE``, ``OWN_CALL_ABOVE_RIGHTS``,
    ``OWN_CALL_RESERVED`` and ``SUPERUSER_ONLY_DECISION``, at the decision and at
    the forward, and ``SIGN_IN_WAY_NOT_ALLOWED``, at the decision only. It
    is empty on the other entries. At the forward ``actor`` stays empty, because
    reststroke acts there; with several approvals, ``person`` says which person
    the entry is about.

    Entries are only added: the model refuses a change and a deletion, except in the purge.
    An entry cites a call and a user by reference and copies no
    content. PROTECT keeps the entries when a call or a user is deleted.

    ``requester``, ``origin_reference`` and ``rights_class`` are copies of the
    values of the call, taken when the entry is added: they stay true if
    the call changes, and they let the entries answer who requested, which
    request in the AI tool, and whether the call was within the rights of the
    requester, without reading the call.

    An entry whose status changes (the arrival, the decision, the forward, the
    expiry, the stop of an agent) also writes one log line on the logger
    ``reststroke.transitions``, only when the transaction that holds the
    entry is stored: a step that is cancelled writes no line. The line holds
    identifiers and codes only.
    """

    created_at = models.DateTimeField(_("time"), default=timezone.now)
    call = models.ForeignKey(
        Call,
        on_delete=models.PROTECT,
        related_name="audit_entries",
        verbose_name=_("call"),
    )
    # The next three are set from the call when the entry is added, never given
    # by the caller (``save()``).
    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reststroke_audit_entries_as_requester",
        verbose_name=_("requester"),
    )
    origin_reference = models.CharField(_("origin reference"), max_length=255)
    # Empty for a call refused before it is classed, as ``Call.rights_class``.
    rights_class = models.CharField(
        _("class of the call"),
        max_length=16,
        choices=Call.RightsClass,
        blank=True,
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
    # The person whom the check of the right to decide is about, as
    # ``person`` of the other records, and for a refused sign-in way at the
    # decision. Empty on every other entry. ``actor`` stays
    # empty at the forward: reststroke acts there.
    person = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reststroke_audit_entries_as_person",
        verbose_name=_("person"),
    )
    rule = models.CharField(_("rule"), max_length=255, blank=True)
    # The version of the rule that decided or observed the call, None when no version is known.
    rule_version = models.PositiveIntegerField(_("rule version"), null=True, blank=True)
    # Empty for a new call.
    old_status = models.CharField(_("old state"), max_length=32, blank=True)
    new_status = models.CharField(_("new state"), max_length=32)
    # A code, never a free text.
    reason_code = models.CharField(_("reason code"), max_length=64, blank=True)
    # The fingerprint of the step. At the arrival only the entry of an accepted
    # call and the entries of its facts keep one.
    fingerprint = models.CharField(_("fingerprint"), max_length=64, blank=True)

    class Meta:
        ordering = ("created_at", "pk")
        verbose_name = _("audit entry")
        verbose_name_plural = _("audit entries")

    def __str__(self) -> str:
        return f"#{self.pk}"

    def save(self, **kwargs: Any) -> None:
        """Copy the requester, origin reference and class from the call, then insert."""
        if self._state.adding:
            self.requester_id = self.call.requester_id
            self.origin_reference = self.call.origin_reference
            self.rights_class = self.call.rights_class
        adding = self._state.adding
        super().save(**kwargs)
        if adding and self.old_status != self.new_status:
            transaction.on_commit(self._log_transition)

    def _log_transition(self) -> None:
        """Write the log line of the transition: identifiers and codes only."""
        logger.info(
            "call %s: %s -> %s, reason=%s actor=%s rule=%s rule_version=%s",
            self.call_id,
            self.old_status or "(new)",
            self.new_status,
            self.reason_code or "-",
            self.actor_id or "-",
            self.rule or "-",
            self.rule_version if self.rule_version is not None else "-",
            extra=log_fields(
                Event.CALL_TRANSITION,
                call_id=str(self.call_id),
                stable_id=str(self.call.stable_id),
                old_status=self.old_status or None,
                new_status=str(self.new_status),
                reason_code=self.reason_code or None,
                actor_id=self.actor_id,
                rule_id=self.rule or None,
                rule_version=self.rule_version,
            ),
        )
