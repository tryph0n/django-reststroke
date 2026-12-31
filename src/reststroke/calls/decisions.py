"""The decision of a person on a call that waits, and the one that closed a call."""

from collections.abc import Iterable, Mapping

from django.contrib.auth.models import AbstractUser
from django.db import transaction
from django.db.models import (
    Case,
    OuterRef,
    Prefetch,
    Q,
    QuerySet,
    Subquery,
    Value,
    When,
)
from django.db.models.functions import Coalesce
from django.db.models.lookups import Exact
from django.http import HttpRequest
from django.views.decorators.debug import sensitive_variables

from reststroke.calls.precedents import Precedents
from reststroke.calls.value_copy import is_copied, value_to_copy
from reststroke.models import AuditEntry, Call, Decision
from reststroke.rights import decision_fact, decision_refusal
from reststroke.rules.in_force import requirements_now, rules_in_force
from reststroke.rules.personal import make_personal_rule, offers_personal_rule
from reststroke.sign_in_ways import SIGN_IN_WAY_NOT_ALLOWED, sign_in_allowed
from reststroke.signals import send_call_refused
from reststroke.statuses import CallStatus
from reststroke.utils.codes import DEADLINE_PASSED

# The call does not wait for a decision any more.
ALREADY_DECIDED = "already_decided"
# The fingerprint sent differs from the stored call, or the stored call differs
# from the call that arrived and an acceptance is asked.
FINGERPRINT_MISMATCH = "fingerprint_mismatch"

# The person already accepted the call, which needs the acceptance of several
# distinct persons: a second acceptance by one person is no second check.
ALREADY_APPROVED = "already_approved"
# The call needs the copy of its main argument (``value_to_copy()``), and the
# person gave none or another text. The entry never holds the text typed.
VALUE_NOT_COPIED = "value_not_copied"
# The audit entry of an acceptance before the last one: the call stays waiting.
APPROVAL_RECORDED = "approval_recorded"

# The code that the signal ``call_refused`` gives for a refusal by a person. The
# decision keeps the reason of the person, which no signal gives.
REFUSED_BY_PERSON = "refused_by_person"

# The reasons that a person chooses from to refuse a call. The agent gets the
# code, and never the details that the person writes with it.
NOT_REQUESTED = "not_requested"
WRONG_VALUE = "wrong_value"
AGAINST_POLICY = "against_policy"
OTHER = "other"

PERSON_REASONS = (NOT_REQUESTED, WRONG_VALUE, AGAINST_POLICY, OTHER)
# These two say too little alone to the persons who read the decision later.
REASONS_WITH_DETAILS = frozenset({WRONG_VALUE, OTHER})

_STATUS_OF_OUTCOME = {
    Decision.Outcome.ACCEPTED: CallStatus.ACCEPTED,
    Decision.Outcome.REFUSED: CallStatus.REFUSED,
}

# The outcome of the decision that gives each status.
_CLOSING_OUTCOME = {
    CallStatus.ACCEPTED: Decision.Outcome.ACCEPTED,
    CallStatus.FORWARDED: Decision.Outcome.ACCEPTED,
    CallStatus.REFUSED: Decision.Outcome.REFUSED,
}


def decisions_with_persons() -> Prefetch:
    """Return the prefetch of the decisions of calls, each with who decided.

    With it, ``closing_decision()`` and a text that names who decided make no
    query.
    """
    return Prefetch("decisions", Decision.objects.select_related("decided_by"))


def closing_decision(call: Call) -> Decision | None:
    """Return the decision that gave the status of the call, or None.

    It is the last decision of the call when its outcome gave the status: an
    acceptance for an accepted or forwarded call, a refusal for a refused call.
    A pending or expired call has none. Nor has a call refused at arrival or
    before the forward, which no rule and no person decided: an accepted call
    that changes waits again and keeps its acceptance, so the last decision of
    such a call can be an acceptance that did not close it.

    Args:
        call: The call, with its ``decisions`` readable.
    """
    decisions = list(call.decisions.all())
    last = decisions[-1] if decisions else None
    if last is not None and last.outcome == _CLOSING_OUTCOME.get(call.status):
        return last
    return None


def closed_by_person() -> Coalesce:
    """Return, for a query of calls, the outcome that a person closed each call with.

    It is the outcome of ``closing_decision()`` when a person made that decision,
    for calls that are too many to load; "" for every other call: one that a rule
    decided, one that waits or expired, and one that reststroke refused.
    """
    gave_the_status = Q()
    for status, outcome in _CLOSING_OUTCOME.items():
        gave_the_status |= Q(Exact(OuterRef("status"), status), outcome=outcome)
    # One subquery: with one for each status, the cost that PostgreSQL estimates
    # made it compile the query for longer than it ran.
    last = (
        Decision.objects.filter(call=OuterRef("pk"))
        .order_by("-decided_at", "-pk")
        .annotate(
            by_person=Case(
                When(gave_the_status, decided_by__isnull=False, then="outcome"),
                default=Value(""),
            )
        )
        .values("by_person")[:1]
    )
    return Coalesce(Subquery(last), Value(""))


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


def approval_filter(fingerprint: str) -> Q:
    """Return the condition that makes an acceptance count as an approval.

    ``is_approval()`` is the same condition for a decision in memory.

    An acceptance counts when a person made it and its fingerprint is
    ``fingerprint``, the one of the call now: the acceptance of an earlier
    version of the call, or by a rule, counts for none. This is the one
    definition: the decision, the forward and the answer to the agent all use
    it, so they read the same persons.
    """
    return Q(
        outcome=Decision.Outcome.ACCEPTED,
        fingerprint=fingerprint,
        decided_by__isnull=False,
    )


def is_approval(decision: Decision, fingerprint: str) -> bool:
    """Return whether the acceptance counts as an approval, in memory.

    It is the Python form of ``approval_filter()``, for decisions that a page
    already loaded: the same three conditions, so the two read the same
    persons.
    """
    return (
        decision.outcome == Decision.Outcome.ACCEPTED
        and decision.fingerprint == fingerprint
        and decision.decided_by_id is not None
    )


def approvals_of(call: Call, fingerprint: str) -> QuerySet[Decision]:
    """Return the acceptances that count as approvals of the call, in order."""
    return call.decisions.filter(approval_filter(fingerprint))


def approvals_of_calls(fingerprints: Mapping[int, str]) -> QuerySet[Decision]:
    """Return the approvals of several calls, each with its own fingerprint.

    One queryset reads them all: for each call, the decisions of
    ``approval_filter()`` with the fingerprint that ``fingerprints`` gives it.

    Args:
        fingerprints: The fingerprint to use for each call, by call pk. With
            no call, the result is empty.
    """
    wanted = Q()
    for pk, fingerprint in fingerprints.items():
        wanted |= Q(call_id=pk) & approval_filter(fingerprint)
    if not wanted:
        return Decision.objects.none()
    return Decision.objects.filter(wanted)


def approvers_of(call: Call, fingerprint: str) -> set[int]:
    """Return the ids of the persons whose acceptance counts for the call."""
    return set(approvals_of(call, fingerprint).values_list("decided_by_id", flat=True))


def approved_by(user: AbstractUser, calls: Iterable[Call]) -> set[int]:
    """Return the pks of the calls that wait for more acceptances after the user's.

    A call is in the set when the user holds one of its approvals with the
    fingerprint that the call has now (``approval_filter()``), so the user
    cannot accept it again. Only the calls that the user accepted are
    fingerprinted; the other calls add only their ids to the query. It does
    not read the number of approvals, as ``decide()`` does not before
    ``ALREADY_APPROVED``: a call that waits with an approval needed several
    when the user gave it, and a lower number later closes no call. One query
    reads all the calls.

    Args:
        user: The person.
        calls: The pending calls to look at.
    """
    by_pk = {call.pk: call for call in calls}
    accepted = Decision.objects.filter(
        call_id__in=by_pk, decided_by=user, outcome=Decision.Outcome.ACCEPTED
    )
    computed: dict[int, str] = {}
    held = set()
    for decision in accepted:
        pk = decision.call_id
        if pk not in computed:
            computed[pk] = by_pk[pk].compute_fingerprint()
        if is_approval(decision, computed[pk]):
            held.add(pk)
    return held


def acceptance_blocker(call: Call, user: AbstractUser, computed: str) -> str | None:
    """Return the code of why the user cannot accept the pending call now, or None.

    It is ``acceptance_refusal()`` (the call changed, or its deadline passed),
    else ``ALREADY_APPROVED`` for a user who holds one of the approvals of the
    call. The user can still refuse the call. The pages use it to offer or hide
    the acceptance; ``decide()`` checks the same two things under its row lock.

    Args:
        call: The pending call.
        user: The person who reads the page.
        computed: The fingerprint of the call, computed now.
    """
    code = acceptance_refusal(call, computed)
    if code is None and call.pk in approved_by(user, [call]):
        return ALREADY_APPROVED
    return code


class DecisionRefused(Exception):
    """A decision that reststroke refuses, with the code of the reason."""

    def __init__(self, reason_code: str) -> None:
        self.reason_code = reason_code
        super().__init__(reason_code)


class InvalidReason(ValueError):
    """The reason of a decision is not one that ``decide()`` can store."""


@sensitive_variables("details")
def _check_reason(outcome: str, reason_code: str, details: str) -> None:
    """Raise ``InvalidReason`` when the decision cannot have this reason."""
    if outcome != Decision.Outcome.REFUSED:
        if reason_code:
            raise InvalidReason("An acceptance has no reason code.")
    elif reason_code not in PERSON_REASONS:
        raise InvalidReason("The refusal has no known reason code.")
    elif reason_code in REASONS_WITH_DETAILS and not details.strip():
        raise InvalidReason(f"The reason {reason_code} needs details.")


@sensitive_variables("copied_value", "reason")
def decide(
    call: Call,
    user: AbstractUser,
    outcome: str,
    reason: str = "",
    *,
    fingerprint: str,
    reason_code: str = "",
    personal_rule: bool = False,
    copied_value: str | None = None,
    request: HttpRequest | None = None,
) -> Decision:
    """Record the decision of the user on the call, and return it.

    The call is read again under a row lock, so of two decisions at the same
    time only one counts. The right is checked before the sign-in way, the
    sign-in way before the status, the status before the fingerprint, the
    fingerprint before the deadline: a call whose
    deadline has passed can still be refused, but not accepted, even
    before the expiry moves it to "expired". The right must cover the
    sensitivity level of the call, read after the lock, so a level rule
    activated while the decision waited for the lock counts. The
    requester of the call decides it like any other person, unless the call
    arrived above their rights or the tool reserves the decision of one's
    own call to a right that they lack; ``decision_refusal()`` gives the
    code. The status change, the decision and its audit entry are in one
    transaction. A decision that only the superuser status allowed gets a
    second entry in it, with the code of ``decision_fact()``. A refused
    attempt whose code comes from ``decision_refusal()`` or is
    ``SIGN_IN_WAY_NOT_ALLOWED``, and the entry of
    ``decision_fact()``, name the user in ``person``.

    ``request`` is the request of the person, from the inbox or the admin. When
    the host named the sign-in ways that open the pages of reststroke
    (``sign_in_allowed()``), a session that signed in another way gets
    ``SIGN_IN_WAY_NOT_ALLOWED``, also a superuser. This check runs under the lock
    of the call, because the answer can change between the page and the lock.
    With a setting set and no request, the decision is refused too: the check
    fails closed, so a caller that forgets the request is not let in.
    With no setting, no sign-in way is checked.

    ``fingerprint`` is the fingerprint of what the person saw. It must equal
    the fingerprint computed again from the locked call; an acceptance also
    needs the stored call to have the fingerprint of its arrival, because the
    gate forwards the call that it holds. An acceptance stores the fingerprint
    in its decision; every audit entry carries the computed fingerprint.

    A call that needs several approvals (``requirements_now()``: the number of
    its arrival, of its tool now or of a rule in force now) stays waiting
    after an acceptance before the last one: the acceptance writes its decision
    and an audit entry with ``APPROVAL_RECORDED``, and the call keeps its status.
    The acceptance that makes the number of approvers reach the number needed
    accepts the call. A person who already accepted gets ``ALREADY_APPROVED``
    when they accept again, after the checks above; they can still refuse. A
    refusal refuses the call, also after acceptances.

    A refusal needs ``reason_code``, one of ``PERSON_REASONS``: the agent gets
    this code. ``reason`` holds the details that the person wrote, which the
    agent does not get; a code of ``REASONS_WITH_DETAILS`` needs them, and white
    space alone is none. An acceptance takes no code. Any other reason raises
    ``InvalidReason``, after the checks of the right, the sign-in way, the status
    and the fingerprint: a person who may not decide learns nothing from it. It
    is a mistake of the form, so it stores no decision and writes no audit entry.

    A refused decision writes an audit entry with a reason code, then raises
    ``DecisionRefused``. A caller that runs inside its own transaction catches
    ``DecisionRefused``, else its rollback removes the entry.

    An acceptance of a call whose main argument has no precedent needs
    ``copied_value``, the text that the person typed (``value_to_copy()``, compared
    without the spaces and the line breaks at both ends, a carriage return too). With another text, with
    none (a caller that forgets it) and with no answer of the query (a right or a
    level rule changed between two reads), the acceptance gets ``VALUE_NOT_COPIED``,
    after the checks above: a call that changed, expired or was decided is
    reported as such. A refusal never asks for it. The text typed goes nowhere: not
    in the audit entry, the exception or a log.

    ``personal_rule`` asks for a personal rule, a rule on the calls of one person,
    for the user and the
    tool of the call. An acceptance makes it in the same transaction, after
    the audit entries, so a refused decision and a failed audit write make no
    rule. It is made only when ``offers_personal_rule()`` is true for the
    locked call; a refusal, or a request that the box did not offer, makes
    none. The rule waits for a second person to activate it. The returned
    decision has the attribute ``personal_rule``: the rule that this call made
    or found, or None when it made none, so that a page says what happened.
    """
    accepting = outcome == Decision.Outcome.ACCEPTED
    approvers: set[int] = set()
    with transaction.atomic():
        locked = Call.objects.select_for_update().get(pk=call.pk)
        computed = locked.compute_fingerprint()
        # Read once, after the lock: the right, the number of approvals, the fact
        # and the personal rule then judge the call by the same rules.
        rules = rules_in_force([locked.tool_id])[locked.tool_id]
        refusal = decision_refusal(user, locked, rules) or (
            None if sign_in_allowed(request) else SIGN_IN_WAY_NOT_ALLOWED
        )
        if refusal is not None:
            code = refusal
        elif locked.status != CallStatus.PENDING:
            code = ALREADY_DECIDED
        elif fingerprint != computed:
            code = FINGERPRINT_MISMATCH
        elif accepting and (acceptance := acceptance_refusal(locked, computed)):
            code = acceptance
        elif accepting and user.pk in (approvers := approvers_of(locked, computed)):
            code = ALREADY_APPROVED
        elif accepting and not is_copied(
            value_to_copy(
                locked,
                Precedents(user, [locked], {locked.tool_id: rules}).has_precedent(),
            ),
            copied_value,
        ):
            code = VALUE_NOT_COPIED
        else:
            _check_reason(outcome, reason_code, reason)
            new_status = _STATUS_OF_OUTCOME[outcome]
            if (
                accepting
                and len(approvers) + 1 < requirements_now(locked, rules).approvals
            ):
                new_status = CallStatus.PENDING
                AuditEntry.objects.create(
                    call=locked,
                    actor=user,
                    old_status=new_status,
                    new_status=new_status,
                    reason_code=APPROVAL_RECORDED,
                    fingerprint=computed,
                )
            else:
                locked.move_to(new_status, fingerprint=computed, actor=user)
            if new_status == CallStatus.REFUSED:
                send_call_refused(locked, REFUSED_BY_PERSON)
            decision = Decision.objects.create(
                call=locked,
                outcome=outcome,
                decided_by=user,
                reason_code=reason_code,
                reason=reason,
                fingerprint=computed if accepting else "",
            )
            fact = decision_fact(user, locked, rules)
            if fact is not None:
                AuditEntry.objects.create(
                    call=locked,
                    actor=user,
                    person=user,
                    old_status=new_status,
                    new_status=new_status,
                    reason_code=fact,
                    fingerprint=computed,
                )
            decision.personal_rule = None
            if (
                personal_rule
                and accepting
                and offers_personal_rule(user, locked, rules)
            ):
                decision.personal_rule = make_personal_rule(user, locked.tool)
            return decision
        AuditEntry.objects.create(
            call=locked,
            actor=user,
            person=user if refusal is not None else None,
            old_status=locked.status,
            new_status=locked.status,
            reason_code=code,
            fingerprint=computed,
        )
    raise DecisionRefused(code)
