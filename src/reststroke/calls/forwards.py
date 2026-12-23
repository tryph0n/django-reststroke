"""The forward of an accepted call to its tool."""

from django.contrib.auth.models import AbstractUser
from django.db import transaction
from django.utils import timezone

from reststroke.calls.arrivals import (
    INACTIVE_REQUESTER,
    waiting_deadline,
)
from reststroke.calls.decisions import FINGERPRINT_MISMATCH, approvals_of, approvers_of
from reststroke.models import AuditEntry, Call, Decision
from reststroke.rights import (
    DECLARATION_CHANGED,
    REQUESTER_RIGHT_LOST,
    TOOL_REMOVED,
    call_right_and_fact,
    decision_fact,
    decision_refusal,
    target_fact,
    target_refusal,
    target_version_refusal,
)
from reststroke.rules.evaluation import SEVERAL_APPROVALS, TOOL_TO_REVIEW
from reststroke.rules.in_force import requirements_now, rules_in_force
from reststroke.signals import send_call_refused, send_call_waiting
from reststroke.statuses import REQUESTER_LEFT_LIST, CallStatus
from reststroke.utils.codes import AGENT_KEY_ENDED
from reststroke.utils.days import day_of, has_ended
from reststroke.utils.declaration import check_arguments


def _rights_check(
    call: Call, accepted: Decision
) -> tuple[str | None, AbstractUser | None, list[tuple[str, AbstractUser | None]]]:
    """Return the code that bars the forward, the person it is about, and the facts.

    The checks run in this order: the list of the agent still names the requester
    (``REQUESTER_LEFT_LIST``), the key of the agent has not ended (``AGENT_KEY_ENDED``,
    #590: the day of the forward in ``TIME_ZONE`` is after the end date; no save refuses
    the open calls when the day passes, so the forward checks it), the tool still exists
    (``TOOL_REMOVED``), the arguments still match its declaration
    (``DECLARATION_CHANGED``), the requester is active (``INACTIVE_REQUESTER``), the
    requester of a call that is not above their rights can still make calls to the tool
    (``REQUESTER_RIGHT_LOST``), each person who accepted can still decide the call
    (``decision_refusal()``, in the order of their decisions: a right that covers the
    level that the rules in force give now, #671), a call that a rule accepted goes to a
    tool that a person reviewed (``TOOL_TO_REVIEW``, #292), the number of distinct
    persons who accepted the call reaches the number that the call needs now
    (``requirements_now()``: of its arrival, of its tool or of a rule in force) when
    that number is above 1 (``SEVERAL_APPROVALS``, #599, #674), and last the requester
    can still see each target (``target_refusal()``), then no target changed since the
    arrival (``target_version_refusal()``, ``TARGET_CHANGED``, #602). A call that a rule accepted has no
    person, so a number above 1 refuses it. The list comes first, as at the arrival, so
    the answer for a requester whom the list no longer names depends on no other check.
    It catches a change of the list that ``reststroke.agent_lists`` did not refuse: a
    write that skips its signals, or a race with an arrival (#267). The tool and the
    declaration come next, because the other checks need them. The review check applies
    only to a call that a rule accepted, because a person who accepted decided that
    call, and the review guards only the "accept" rules (#187). It refuses the call and
    does not make it wait again: a call that a rule accepted has no deadline, and a call
    that waits again gets one, which the fingerprint covers, so a person could refuse it
    but not accept it. The functions of the host run last, only when all the rights
    hold. Each check reads the database: no cache. The rules in force are read once, so
    the persons and their number are judged by the same rules.

    The person is the first person who accepted and lost the right to decide, when the
    code comes from that check, else None (#667). Each fact comes with its person:
    the person of ``decision_fact()``, None for the facts about the requester.

    When all the rights hold, the code is None and the list holds the facts that the
    audit keeps about them (#44): the fact of ``call_right_and_fact()`` for the
    requester of a call that is not above their rights, the fact of ``decision_fact()``
    for each person who accepted, in the order of their decisions, then the fact of
    ``target_fact()`` for the requester. The fact of the requester's right comes from
    the reads of the check of this right. When a right does not hold, the list is empty.
    """
    # Reads the agent row and the rows of its list, and locks none of them: the
    # forward holds only the lock of the call, the last in the lock order.
    if not call.agent.may_act_for(call.requester):
        return REQUESTER_LEFT_LIST, None, []
    if has_ended(call.agent.key_end_date, day_of(timezone.now())):
        return AGENT_KEY_ENDED, None, []
    tool = call.tool
    if tool is None:
        return TOOL_REMOVED, None, []
    if check_arguments(tool.arguments, call.arguments) is not None:
        return DECLARATION_CHANGED, None, []
    requester = call.requester
    if not requester.is_active:
        return INACTIVE_REQUESTER, None, []
    facts: list[tuple[str | None, AbstractUser | None]] = []
    if call.rights_class != Call.RightsClass.ABOVE:
        may_call, fact = call_right_and_fact(requester, tool)
        if not may_call:
            return REQUESTER_RIGHT_LOST, None, []
        facts.append((fact, None))
    rules = rules_in_force([tool.pk])[tool.pk]
    if accepted.decided_by is not None:
        for approval in approvals_of(call, accepted.fingerprint).select_related(
            "decided_by"
        ):
            refusal = decision_refusal(approval.decided_by, call, rules)
            if refusal is not None:
                return refusal, approval.decided_by, []
            facts.append(
                (decision_fact(approval.decided_by, call, rules), approval.decided_by)
            )
    elif tool.to_review:
        return TOOL_TO_REVIEW, None, []
    needed = requirements_now(call, rules).approvals
    if needed > 1 and len(approvers_of(call, accepted.fingerprint)) < needed:
        return SEVERAL_APPROVALS, None, []
    refusal = target_refusal(requester, tool, call.arguments)
    if refusal is not None:
        return refusal, None, []
    changed = target_version_refusal(call, tool)
    if changed is not None:
        return changed, None, []
    facts.append((target_fact(requester, tool, call.arguments, call), None))
    return None, None, [(fact, who) for fact, who in facts if fact is not None]


def forward_call(call_id: str) -> tuple[Call, bool]:
    """Mark an accepted call as forwarded when it is unchanged and its rights hold.

    Return the call and whether this forward passed it to its tool.

    The call is read under a row lock, so of two forwards at the same time only one
    passes. An accepted call whose fingerprint, computed again, is the fingerprint of
    its last accepted decision has its rights checked again (``_rights_check()``), for
    each person who accepted with that fingerprint, and the number of those persons is
    checked against the approvals that the call needs now (#599, #674). It becomes
    FORWARDED when they hold, with one more audit entry for each fact that the check
    gives (#44), and REFUSED with an audit entry that has the reason code when they do
    not. No rule and no person decides this refusal, so it has no decision, as a
    refusal at entry. An accepted call that differs waits again (PENDING) with an
    audit entry that has a reason code and the fingerprint that the forward compared.
    If it has no deadline, because a rule accepted it at arrival, it gets one in the
    same step, from its arrival time as at arrival (#211). The stored fingerprint
    stays the fingerprint of the arrival, so a person can refuse the call but not
    accept it. A call in another status is not changed and gets no entry.

    ``Call.DoesNotExist`` or ``ValueError`` tells that no call has this
    identifier.
    """
    with transaction.atomic():
        locked = Call.objects.select_for_update().get(pk=call_id)
        if locked.status != CallStatus.ACCEPTED:
            return locked, False
        computed = locked.compute_fingerprint()
        accepted = locked.decisions.filter(outcome=Decision.Outcome.ACCEPTED).last()
        if accepted is not None and accepted.fingerprint == computed:
            code, person, facts = _rights_check(locked, accepted)
            if code is None:
                new_status = CallStatus.FORWARDED
                code = ""
            else:
                new_status = CallStatus.REFUSED
        else:
            new_status = CallStatus.PENDING
            code = FINGERPRINT_MISMATCH
            person = None
            facts = []
        if new_status == CallStatus.PENDING and locked.deadline is None:
            locked.deadline = waiting_deadline(locked)
        locked.move_to(
            new_status,
            fingerprint=computed,
            reason_code=code,
            person=person,
            also=("deadline",),
        )
        for fact, fact_person in facts:
            AuditEntry.objects.create(
                call=locked,
                person=fact_person,
                old_status=new_status,
                new_status=new_status,
                reason_code=fact,
                fingerprint=computed,
            )
        if new_status == CallStatus.PENDING:
            send_call_waiting(locked)
        elif new_status == CallStatus.REFUSED:
            send_call_refused(locked, code)
        return locked, new_status == CallStatus.FORWARDED
