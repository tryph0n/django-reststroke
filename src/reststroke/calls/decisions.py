"""The decision of a person on a call that waits."""

from django.contrib.auth.models import AbstractUser
from django.db import transaction

from reststroke.models import AuditEntry, Call, Decision
from reststroke.rights import decision_fact, decision_refusal
from reststroke.rules.personal import make_personal_rule, offers_personal_rule
from reststroke.signals import send_call_refused
from reststroke.statuses import CallStatus

# The call does not wait for a decision any more.
ALREADY_DECIDED = "already_decided"
# The fingerprint sent differs from the stored call, or the stored call differs
# from the call that arrived and an acceptance is asked.
FINGERPRINT_MISMATCH = "fingerprint_mismatch"
# The deadline of the call has passed: it cannot be accepted any more, and its
# expiry gives this code to the gate (#183).
DEADLINE_PASSED = "deadline_passed"

# The code that the signal ``call_refused`` gives for a refusal by a person. The
# decision keeps the text of the person, which no signal gives (#501).
REFUSED_BY_PERSON = "refused_by_person"

_STATUS_OF_OUTCOME = {
    Decision.Outcome.ACCEPTED: CallStatus.ACCEPTED,
    Decision.Outcome.REFUSED: CallStatus.REFUSED,
}


def acceptance_refusal(call: Call, computed: str) -> str | None:
    """Return the code of why the call cannot be accepted, or None.

    ``computed`` is the fingerprint computed from the call now. A call that
    changed since it arrived gives ``FINGERPRINT_MISMATCH``, before a passed
    deadline gives ``DEADLINE_PASSED``.
    """
    if call.fingerprint != computed:
        return FINGERPRINT_MISMATCH
    if call.deadline_passed():
        return DEADLINE_PASSED
    return None


class DecisionRefused(Exception):
    """A decision that reststroke refuses, with the code of the reason."""

    def __init__(self, reason_code: str) -> None:
        self.reason_code = reason_code
        super().__init__(reason_code)


def decide(
    call: Call,
    user: AbstractUser,
    outcome: str,
    reason: str = "",
    *,
    fingerprint: str,
    personal_rule: bool = False,
) -> Decision:
    """Record the decision of the user on the call, and return it.

    The call is read again under a row lock, so of two decisions at the same
    time only one counts. The right is checked before the status, the status
    before the fingerprint, the fingerprint before the deadline: a call whose
    deadline has passed can still be refused, but not accepted (#183), even
    before the expiry moves it to "expired". The requester of the call decides
    it like any other person, unless the call arrived above their rights (#124)
    or the tool reserves the decision of one's own call to a right that they
    lack (#179); ``decision_refusal()`` gives the code. The status change, the
    decision and its audit entry are in one transaction (#18). A decision that
    only the superuser status allowed gets a second entry in it, with the code
    of ``decision_fact()`` (#44).

    ``fingerprint`` is the fingerprint of what the person saw. It must equal
    the fingerprint computed again from the locked call; an acceptance also
    needs the stored call to have the fingerprint of its arrival, because the
    gate forwards the call that it holds. An acceptance stores the fingerprint
    in its decision; every audit entry carries the computed fingerprint.

    A refused decision writes an audit entry with a reason code, then raises
    ``DecisionRefused``. A caller that runs inside its own transaction catches
    ``DecisionRefused``, else its rollback removes the entry.

    ``personal_rule`` asks for the personal rule of #493 for the user and the
    tool of the call. An acceptance makes it in the same transaction, after
    the audit entries, so a refused decision and a failed audit write make no
    rule. It is made only when ``offers_personal_rule()`` is true for the
    locked call; a refusal, or a request that the box did not offer, makes
    none. The rule waits for a second person to activate it. The returned
    decision has the attribute ``personal_rule``: the rule that this call made
    or found, or None when it made none, so that a page says what happened.
    """
    new_status = _STATUS_OF_OUTCOME[outcome]
    with transaction.atomic():
        locked = Call.objects.select_for_update().get(pk=call.pk)
        computed = locked.compute_fingerprint()
        refusal = decision_refusal(user, locked)
        if refusal is not None:
            code = refusal
        elif locked.status != CallStatus.PENDING:
            code = ALREADY_DECIDED
        elif fingerprint != computed:
            code = FINGERPRINT_MISMATCH
        elif (
            outcome == Decision.Outcome.ACCEPTED
            and (acceptance := acceptance_refusal(locked, computed)) is not None
        ):
            code = acceptance
        else:
            locked.move_to(new_status, fingerprint=computed, actor=user)
            if new_status == CallStatus.REFUSED:
                send_call_refused(locked, REFUSED_BY_PERSON)
            decision = Decision.objects.create(
                call=locked,
                outcome=outcome,
                decided_by=user,
                reason=reason,
                fingerprint=computed if outcome == Decision.Outcome.ACCEPTED else "",
            )
            fact = decision_fact(user, locked)
            if fact is not None:
                AuditEntry.objects.create(
                    call=locked,
                    actor=user,
                    old_status=new_status,
                    new_status=new_status,
                    reason_code=fact,
                    fingerprint=computed,
                )
            decision.personal_rule = None
            if (
                personal_rule
                and outcome == Decision.Outcome.ACCEPTED
                and offers_personal_rule(user, locked)
            ):
                decision.personal_rule = make_personal_rule(user, locked.tool)
            return decision
        AuditEntry.objects.create(
            call=locked,
            actor=user,
            old_status=locked.status,
            new_status=locked.status,
            reason_code=code,
            fingerprint=computed,
        )
    raise DecisionRefused(code)
