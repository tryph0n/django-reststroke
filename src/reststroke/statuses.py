"""The statuses of the requests and of the runs, and the changes between them.

This module is the only place that defines them. The models refuse, at each
save, a status change that the transitions below do not allow.
"""

from collections.abc import Mapping

from django.db import models
from django.utils.translation import gettext_lazy as _

# For each status, the statuses that it can change to. The key None gives the
# statuses of a new row. A status that is not a key is final.
type Transitions = Mapping[str | None, frozenset[str]]


class TransitionNotAllowed(Exception):
    """A status change that the transitions of this module do not allow."""


class RequestStatus(models.TextChoices):
    """The status of a request (``ProposedAction``)."""

    PENDING = "pending", _("Pending")
    APPROVED = "approved", _("Approved")
    EXECUTED = "executed", _("Executed")
    REJECTED = "rejected", _("Rejected")
    EXPIRED = "expired", _("Expired")
    # The checks of the proposal refused it, so it never reaches a person.
    REFUSED_AT_PROPOSAL = "refused_at_proposal", _("Refused at proposal")
    # The checks of the execution refused it: target changed or deleted,
    # rights lost, request modified, action no longer declared, or parameters
    # that no longer match it.
    REFUSED_AT_EXECUTION = "refused_at_execution", _("Refused at execution")
    FAILED = "failed", _("Failed")


class RunStatus(models.TextChoices):
    """The status of an agent run (``AgentRun``) in its current turn."""

    QUEUED = "queued", _("Queued")
    RUNNING = "running", _("Running")
    WAITING_FOR_APPROVAL = "waiting_for_approval", _("Waiting for approval")
    FINISHED = "finished", _("Finished")
    FAILED = "failed", _("Failed")


REQUEST_TRANSITIONS: Transitions = {
    None: frozenset({RequestStatus.PENDING, RequestStatus.REFUSED_AT_PROPOSAL}),
    RequestStatus.PENDING: frozenset(
        {RequestStatus.APPROVED, RequestStatus.REJECTED, RequestStatus.EXPIRED}
    ),
    RequestStatus.APPROVED: frozenset(
        {
            RequestStatus.EXECUTED,
            RequestStatus.REFUSED_AT_EXECUTION,
            RequestStatus.FAILED,
        }
    ),
}

RUN_TRANSITIONS: Transitions = {
    None: frozenset({RunStatus.QUEUED}),
    # The task of the turn starts, or the run fails before the task runs (for
    # example, a task that stays lost after its retry).
    RunStatus.QUEUED: frozenset({RunStatus.RUNNING, RunStatus.FAILED}),
    # The turn closes with requests that wait for a decision, or with requests
    # that are all final already, so the resume is enqueued at once. Or the
    # agent gives its answer, or the run fails.
    RunStatus.RUNNING: frozenset(
        {
            RunStatus.WAITING_FOR_APPROVAL,
            RunStatus.QUEUED,
            RunStatus.FINISHED,
            RunStatus.FAILED,
        }
    ),
    # Each request of the turn is final: the resume is enqueued.
    RunStatus.WAITING_FOR_APPROVAL: frozenset({RunStatus.QUEUED}),
}


def check_transition(transitions: Transitions, old: str | None, new: str) -> None:
    """Raise ``TransitionNotAllowed`` if ``transitions`` forbid ``old`` -> ``new``.

    ``old`` is None for a new row. A status that stays the same is no change.
    """
    if new != old and new not in transitions.get(old, frozenset()):
        raise TransitionNotAllowed(f"Status change not allowed: {old} -> {new}")
