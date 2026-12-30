"""The arrival of a tool call from a gate."""

import logging
from collections.abc import Iterable
from datetime import date, datetime, timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AbstractUser
from django.db import connection, transaction
from django.db.models import Count, F
from django.utils import timezone

from reststroke.calls.decisions import OTHER, approvals_of_calls
from reststroke.models import (
    Agent,
    AgentSession,
    AuditEntry,
    Call,
    Decision,
    Rule,
    RuleVersion,
    Tool,
)
from reststroke.rights import (
    DECLARATION_CHANGED,
    NO_RIGHT_TO_DECIDE,
    OWN_CALL_ABOVE_RIGHTS,
    OWN_CALL_RESERVED,
    REQUESTER_RIGHT_LOST,
    TARGET_NOT_DECLARED,
    TARGET_NOT_FOUND,
    TARGET_NOT_VISIBLE,
    agent_has_right,
    call_right_and_fact,
    can_make_call,
    target_fact,
    target_refusal,
    target_versions,
)
from reststroke.rules.evaluation import (
    REFUSED_BY_RULE,
    AcceptFacts,
    Requirements,
    RuleOutcome,
    call_requirements,
    evaluate_rules,
    has_accept_rule,
    observed_rules,
)
from reststroke.rules.in_force import rules_in_force
from reststroke.signals import send_call_refused, send_call_waiting
from reststroke.statuses import AGENT_KEY_CHANGED, REQUESTER_LEFT_LIST, CallStatus
from reststroke.utils.codes import (
    AGENT_DISABLED,
    AGENT_KEY_ENDED,
    NOT_ALLOWED,
    UNKNOWN_AGENT,
    UNKNOWN_REQUESTER,
)
from reststroke.utils.days import day_of, has_ended, start_of_day
from reststroke.utils.declaration import (
    UNSTORABLE_CHARACTER,
    check_arguments,
    is_target,
)
from reststroke.utils.depth import is_too_deep
from reststroke.utils.keys import key_hash
from reststroke.utils.log_fields import (
    Event,
    log_fields,
)
from reststroke.utils.text import has_unstorable, visible, visible_text

# The name that Public API publishes, kept when the module moves.
logger = logging.getLogger("reststroke.arrivals")

# The requester, server, tool, session reference or origin reference holds
# U+0000 or a surrogate code point. No stored name has one, and a visible mark
# would change a reference, so the request is an error.
INVALID_CHARACTER = "invalid_character"
# The arguments nest mappings and lists deeper than ``MAX_DEPTH``. The call is
# stored with no arguments, because the fingerprint and the admin page read them
# with recursion.
ARGUMENTS_TOO_DEEP = "arguments_too_deep"
# The list of the agent does not name the requester, as a person or through a
# group, or the agent has no list.
REQUESTER_NOT_ALLOWED = "requester_not_allowed"
# No tool has this server and name.
UNKNOWN_TOOL = "unknown_tool"
# The requester is an inactive user: an inactive user has no rights.
INACTIVE_REQUESTER = "inactive_requester"
# The requester made as many calls above their rights today as the host allows.
DAILY_LIMIT_REACHED = "daily_limit_reached"
DEFAULT_DAILY_LIMIT = 1000
# The codes that tell a fact about a named person: an account state or a right.
# The gate gets the stored code only when the list of the agent of the call names
# that person at the time of the answer, else ``NOT_ALLOWED`` (``refusals_of()``):
# the requester, or each person who accepted for ``NO_RIGHT_TO_DECIDE``.
# ``REQUESTER_NOT_ALLOWED`` is one of them so that the gate gets, for a requester
# outside the list of the agent, the answer that it gets for an unknown requester
# (``reststroke.gate.client``).
COARSE_CODES = frozenset(
    {
        REQUESTER_NOT_ALLOWED,
        REQUESTER_LEFT_LIST,
        INACTIVE_REQUESTER,
        REQUESTER_RIGHT_LOST,
        NO_RIGHT_TO_DECIDE,
        DAILY_LIMIT_REACHED,
        OWN_CALL_RESERVED,
        OWN_CALL_ABOVE_RIGHTS,
    }
)
# How long a call waits for a person when RESTSTROKE_DEADLINE_SECONDS is unset.
DEFAULT_DEADLINE_SECONDS = 24 * 60 * 60


def waiting_deadline(call: Call) -> datetime:
    """Return the deadline of a call that waits for a person.

    The deadline is the arrival time of the call plus
    ``RESTSTROKE_DEADLINE_SECONDS``, a number of seconds (one day when unset).
    The arrival and the forward of a call that waits again both use it.
    """
    return call.created_at + timedelta(
        seconds=getattr(
            settings, "RESTSTROKE_DEADLINE_SECONDS", DEFAULT_DEADLINE_SECONDS
        )
    )


def _lock_requester(requester: AbstractUser) -> None:
    """Lock the row of the requester until the end of the transaction.

    The lock does not cover the key of the row (``FOR NO KEY UPDATE``): the
    deferred foreign key checks of a concurrent arrival of the same requester
    take ``FOR KEY SHARE`` on the row at commit, and a stronger lock would
    deadlock with them. A second call in the same transaction waits for nothing.
    """
    type(requester)._default_manager.select_for_update(no_key=True).get(pk=requester.pk)


def _daily_limit_reached(requester: AbstractUser, now: datetime) -> bool:
    """Return whether the requester used up the calls above their rights today.

    The limit is ``RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT`` (default 1000). The day
    starts at midnight in the default time zone, for the day of ``now``, the
    one reading of the clock of the arrival. The count holds the calls
    classed above the rights: a call refused at entry has no class, so it does
    not count, and neither does a call within the rights. The row of the
    requester is locked until the end of the transaction, so two calls of this
    requester at the same moment cannot both pass the last call of the limit
    (``_lock_requester()``).
    """
    limit = getattr(
        settings, "RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT", DEFAULT_DAILY_LIMIT
    )
    _lock_requester(requester)
    used = Call.objects.filter(
        requester=requester,
        rights_class=Call.RightsClass.ABOVE,
        created_at__gte=start_of_day(now),
    ).count()
    return used >= limit


def _has_budget(rule: Rule) -> bool:
    """Return whether the rule is an active "accept" rule with a daily budget.

    A rule in observation decides no call, so it takes no lock and has no budget.
    """
    text = rule.in_force
    return (
        text.effect == Rule.Effect.ACCEPT
        and text.mode == Rule.Mode.ACTIVE
        and text.daily_budget is not None
    )


def _kind_id_of(tool: Tool | None, cited: Rule | None) -> int | None:
    """Return the pk of the kind of work that a new call gets, or ``None``.

    It is the kind of the version that the call cites, else the kind of the
    tool. The cited rule is the evaluated row, so its version is the text that
    decided, and no new read of the rule is made. A rule in observation is never
    cited, and a waiting text is no version, so neither gives a kind.
    """
    if cited is not None and cited.in_force.kind_id is not None:
        return cited.in_force.kind_id
    return None if tool is None else tool.kind_id


def _lock_budgets(
    rules: list[Rule], now: datetime
) -> tuple[list[Rule], frozenset[int]]:
    """Lock the "accept" rules that have a daily budget and count their use today.

    Each such rule is read again under the lock, with no join, and that row
    replaces its first read. Its version in force is then read in one more query,
    after the lock: a join in the lock query could pair the rule row from after a
    concurrent activation with the version row from before it, because under
    Read Committed a locked row is checked again but the joined rows are not. So
    the text, the budget, the dates and the version that decide the call come
    from the version in force at the lock.

    Args:
        rules: The rules of the tool, in pk order, each with its version in
            force, read with no lock.
        now: The one reading of the clock of the arrival; the day of the
            count starts at midnight of its day.

    Returns:
        The rules to evaluate, and the pks of those whose budget is used up
        since midnight.
    """
    pks = [rule.pk for rule in rules if _has_budget(rule)]
    if not pks:
        return rules, frozenset()
    locked = {
        rule.pk: rule
        for rule in Rule.objects.select_for_update().filter(pk__in=pks).order_by("pk")
    }
    versions = RuleVersion.objects.in_bulk(
        [rule.in_force_id for rule in locked.values()]
    )
    for rule in locked.values():
        rule.in_force = versions[rule.in_force_id]
    rules = [locked.get(rule.pk, rule) for rule in rules]
    budgets = {
        rule.pk: rule.in_force.daily_budget for rule in rules if _has_budget(rule)
    }
    counts = {
        row["rule"]: row["n"]
        for row in Decision.objects.filter(
            outcome=Decision.Outcome.ACCEPTED,
            rule__in=[str(pk) for pk in budgets],
            decided_at__gte=start_of_day(now),
        )
        .values("rule")
        .annotate(n=Count("pk"))
    }
    return rules, frozenset(
        pk for pk, budget in budgets.items() if counts.get(str(pk), 0) >= budget
    )


class ArrivalError(Exception):
    """A request that cannot become a stored call, with the code of the reason."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def find_agent(agent_key: str) -> Agent | None:
    """Return the agent whose key hash is the hash of ``agent_key``, or ``None``.

    A key with U+0000 or a surrogate code point is a key of no agent: no key
    that reststroke makes has one. It writes no log line, so each caller says
    what it refused.
    """
    if has_unstorable(agent_key):
        return None
    return Agent.objects.filter(key_hash=key_hash(agent_key)).first()


def _agent_of_key(agent_key: str) -> Agent:
    """Return the agent of ``agent_key``, or raise ``ArrivalError(UNKNOWN_AGENT)``.

    The error comes with a log line that names the attempt and not the key.
    """
    agent = find_agent(agent_key)
    if agent is None:
        logger.warning(
            "arrival refused: no agent has the key of the call",
            extra=log_fields(Event.ARRIVAL_AGENT_KEY_UNKNOWN),
        )
        raise ArrivalError(UNKNOWN_AGENT)
    return agent


def _agent_refusal(agent: Agent, agent_key: str, today: date) -> str | None:
    """Return the code that refuses the call of the agent now, or ``None``.

    The agent is read under a shared lock on its row. The disable of an agent
    and the making of a new key write its row (``Agent.save()``) before they
    refuse the open calls, and that write waits for this lock until the
    transaction of the arrival ends. So the call ends refused in both orders:
    arrival first, then the save refuses the new call; save first, then this
    read sees it. A call that carries a key other than the stored
    one is refused with ``agent_key_changed``, and a disabled agent replaces
    that code with ``agent_disabled``. A key whose end date is before ``today``
    (the day of the one clock reading of the arrival) is refused with
    ``agent_key_ended``, read with the other two under the same lock, so a save
    of the end date just before the transaction is seen. The lock is
    shared, so arrivals of one agent do not wait for each other.
    ``select_for_update()`` has no shared mode.
    """
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT is_active, key_hash, key_end_date FROM {Agent._meta.db_table} "
            "WHERE id = %s FOR SHARE",
            [agent.pk],
        )
        is_active, stored_hash, end_date = cursor.fetchone()
    if not is_active:
        return AGENT_DISABLED
    if stored_hash != key_hash(agent_key):
        return AGENT_KEY_CHANGED
    if has_ended(end_date, today):
        return AGENT_KEY_ENDED
    return None


def _save_call(
    *,
    agent: Agent,
    requester: AbstractUser,
    tool: Tool | None,
    tool_name: str,
    server_name: str,
    arguments: dict[str, object],
    requester_message: str,
    justification: str,
    evidence: str,
    session_reference: str,
    origin_reference: str,
    requester_proven: bool,
    target_versions: dict[str, str],
    rights_class: str,
    outcome: RuleOutcome,
    requirements: Requirements,
    now: datetime,
) -> Call:
    """Save the session and the call of an arrival, with its fingerprint.

    ``now`` is the arrival time of the call, the one reading of the clock of
    ``receive_call()``.

    Called by ``receive_call()`` inside its transaction, once the outcome is
    final.
    """
    session, _ = AgentSession.objects.get_or_create(
        agent=agent, reference=session_reference
    )
    call = Call(
        agent=agent,
        requester=requester,
        tool=tool,
        tool_name=tool_name,
        server_name=server_name,
        arguments=arguments,
        requester_message=visible_text(requester_message),
        justification=visible_text(justification),
        evidence=visible_text(evidence),
        session=session,
        origin_reference=origin_reference,
        requester_proof=(
            Call.RequesterProof.PROVEN
            if requester_proven
            else Call.RequesterProof.NAMED
        ),
        target_versions=target_versions,
        rights_class=rights_class,
        kind_id=_kind_id_of(tool, outcome.rule),
        approvals_needed=requirements.approvals,
        level=requirements.level,
        status=outcome.status,
        created_at=now,
    )
    if requirements.approvals_source is not None:
        call.approvals_rule, call.approvals_rule_version = requirements.approvals_source
    if requirements.level_source is not None:
        call.level_rule, call.level_rule_version = requirements.level_source
    if call.status == CallStatus.PENDING:
        call.deadline = waiting_deadline(call)
    call.fingerprint = call.compute_fingerprint()
    call.save()
    return call


def _record_call(
    call: Call,
    outcome: RuleOutcome,
    refusal: str | None,
    facts: list[str | None],
    observed: list[tuple[Rule, str]],
) -> None:
    """Send the signal and write the decision and the audit entries of a call.

    Called by ``receive_call()`` inside its transaction, right after
    ``_save_call()``, so the signal carries the saved call. ``refusal`` is
    the code of a refusal by a check, or None when the call was classed by
    the rules: a refused call gets a ``Decision`` only when a rule refused
    it, and an accepted call always gets one.
    """
    if call.status == CallStatus.PENDING:
        send_call_waiting(call)
    elif call.status == CallStatus.REFUSED:
        send_call_refused(call, REFUSED_BY_RULE if refusal is None else refusal)
    cited = "" if outcome.rule is None else str(outcome.rule.pk)
    # The cited rule is the evaluated row, so its version is the text that decided.
    cited_version = None if outcome.rule is None else outcome.rule.in_force.number
    if call.status == CallStatus.ACCEPTED:
        Decision.objects.create(
            call=call,
            outcome=Decision.Outcome.ACCEPTED,
            rule=cited,
            rule_version=cited_version,
            fingerprint=call.fingerprint,
            decided_at=call.created_at,
        )
    elif call.status == CallStatus.REFUSED and refusal is None:
        Decision.objects.create(
            call=call,
            outcome=Decision.Outcome.REFUSED,
            rule=cited,
            rule_version=cited_version,
            reason=REFUSED_BY_RULE,
            decided_at=call.created_at,
        )
    fingerprint = call.fingerprint if call.status == CallStatus.ACCEPTED else ""
    AuditEntry.objects.create(
        call=call,
        old_status="",
        new_status=call.status,
        rule=cited,
        rule_version=cited_version,
        reason_code=outcome.reason_code,
        fingerprint=fingerprint,
        created_at=call.created_at,
    )
    for fact in filter(None, facts):
        AuditEntry.objects.create(
            call=call,
            old_status=call.status,
            new_status=call.status,
            reason_code=fact,
            fingerprint=fingerprint,
            created_at=call.created_at,
        )
    for rule, code in observed:
        AuditEntry.objects.create(
            call=call,
            old_status=call.status,
            new_status=call.status,
            rule=str(rule.pk),
            rule_version=rule.in_force.number,
            reason_code=code,
            created_at=call.created_at,
        )


def receive_call(
    *,
    agent_key: str,
    requester: str,
    server: str,
    tool: str,
    session_reference: str,
    origin_reference: str,
    arguments: dict[str, object] | None = None,
    requester_message: str = "",
    justification: str = "",
    evidence: str = "",
    requester_proven: bool = False,
) -> Call:
    """Store a call with the answer of its rules and return it.

    The steps run in this order. Steps 4 to 13 are in one transaction; an
    ``ArrivalError`` stores nothing. Steps 8 to 12 run only when no earlier step
    refused the call: a call refused by a check has no rule, no decision and no
    class.

    The clock is read once, at the start of the transaction. That moment
    gives the day of the end date of the key (step 6), of the daily limit
    (step 10), of the budgets and of the dates of the rules (step 11), and the
    time of the call, of its decision and of its audit entries (step 13), so the
    audit shows the moment that decided the call.

    1. Look up the agent of ``agent_key``.
    2. Check the characters: a name or a reference with U+0000 or a surrogate
       code point is an ``ArrivalError``.
    3. Look up the requester, the tool and its rules. An unknown requester, and
       a requester whose name differs from the one given, are an
       ``ArrivalError``; so is an unknown tool, unless the requester is not in
       the list of the agent (then the call has no tool and the refusal below
       applies).
    4. Check the arguments. A call that does not match the arguments that the
       tool declares, or whose arguments nest deeper than ``MAX_DEPTH`` (code
       ``arguments_too_deep``, stored with no arguments), is refused with no
       rule and no decision: its audit entry holds the code of the reason.
       The same characters as in step 2, in an argument, refuse
       the call, which is stored with a visible mark in place of each.
    5. Lock the requester. Only a call above the rights locks the requester
       row, and only a requester in the list of the agent: a call outside it
       reads no right and takes no lock of its own on the row of the person.
       The row is locked before the agent row, so a change of the
       groups of a person from the user page, which holds the user row before it
       locks the agents, does not deadlock with an arrival above the rights;
       the lock cycles that remain are in ADR-004.
    6. Check the agent. The call of a disabled agent is refused, with no rule
       and no decision: its audit entry holds the code ``agent_disabled``.
       Whether the agent is disabled is read inside the transaction,
       under a shared row lock, so an agent that is disabled after its lookup
       still gets the refusal. So does a call whose key is no longer the
       key of its agent: its audit entry holds the code ``agent_key_changed``.
       So does a call whose key has an end date before the day of the
       arrival: its audit entry holds the code ``agent_key_ended``, which
       ``agent_disabled`` and ``agent_key_changed`` replace. The code of this
       step replaces the code of the arguments.
    7. Check the list of the requester. A call whose requester is not in the
       list of its agent is refused, with no rule and no decision, also when
       the tool is unknown (the call then has no tool): its audit entry holds
       the code ``requester_not_allowed``, and the gate gets ``not_allowed``,
       as for an unknown requester. The list is read again under the
       lock of the agent, so a requester who leaves it after the first read
       leaves no open call. Its code replaces every code before it.
    8. Check that the requester is active. The call of an inactive requester is
       refused, with no rule and no decision: its audit entry holds the code
       ``inactive_requester``.
    9. Check the target. A call that names a record that the requester cannot
       see is refused, with no rule and no decision (audit code
       ``target_not_visible``, ``target_not_found`` or ``target_not_declared``;
       the gate gets ``target_not_visible``
       for the three). The fact ``target_fact()`` is kept for a superuser whom
       the function of the host lets see the targets only with this status. When
       the call passes, the version of each target is read for a tool that
       ``RESTSTROKE_TARGET_VERSION`` names and stored with the call; an
       error of that function, or a value that is not a text, goes up and
       stores nothing.
    10. Check the rights and the daily limit. The fact ``call_right_and_fact()``
        is kept for a call within the rights whose requester has no
        ``CallRight`` on the tool (the right came from the right to decide, or
        from the superuser status alone; the rights class and this fact come
        from the same reads). A call above the rights of a requester who
        already made the daily limit of such calls is refused with the code
        ``daily_limit_reached``, after the check of the target and before the
        rules, and it has no class.
    11. Lock the budgets and evaluate the rules. The rules of the tool give the
        status (no rule waits for a person), and no "accept" rule passes a call
        to a tool to review. An "accept" rule that matches also leaves
        a call above the rights of its requester to a person, with the code
        ``above_rights``, and a call from an agent with no right to the tool,
        with ``agent_without_right``, after the daily budget;
        a "refuse" rule still refuses such a call and no rule leaves it
        waiting. The right of the requester comes from the reads of step 10,
        as the class of step 12 does; the right of the agent is read here, only
        when a rule of the tool has the effect "accept". The "accept" rules that have a
        daily budget are locked first and their acceptances since midnight are
        counted, so two calls at the same moment cannot both pass the last call
        of a budget. Each of these rules is read again under the lock,
        and that row decides and is cited with its version, so the cited
        version is the text that decided. A rule outside its dates has
        no effect: the day is the day of the arrival in the default time
        zone, and the dates are those of the locked row. A rule in observation
        decides nothing and takes no budget; for each one that matches or
        fails, a later audit entry holds its pk, its version and the code of
        the effect it would have given; for an "accept" rule that a
        fact of the tool or of the call would keep from passing the call, the
        code is ``observed_accept_waits``, read by the same function as
        the active rules (``accept_waits_because()``).
    12. Class the call, within the rights of the requester or above them (the
        rights of step 10).
    13. Store the call, after the outcome is final, with the locks held. The
        session, the call, the decision of an accept or refuse rule and the
        audit entry are in the transaction. In the message, the justification
        and the evidence, the characters of step 2 are replaced by a mark
        before the fingerprint and the save. A call that waits for a person
        gets its deadline, its arrival time plus ``RESTSTROKE_DEADLINE_SECONDS``,
        before the fingerprint, which covers it; the other calls have no
        deadline. ``requester_proven`` is the word of the gate that a sign-in
        proved the requester: the call stores it, a refusal included, and no
        check reads it. Each stored call gets its kind of work at
        arrival: the kind of the version that its decision cites, else
        the kind of its tool, else none. It never changes after, and the
        fingerprint does not cover it. The same holds for its sensitivity
        level and its number of approvals, each with the
        rule and version that gave it, computed in step 11 by
        ``call_requirements()``: level 0 and the number of the tool for a call
        refused before the rules run. The audit entry of the arrival is
        followed by one entry for each fact of steps 9 and 10, in their
        order, then one for each rule in observation that matched or failed in step 11.
    """
    # 1. Look up the agent.
    found_agent = _agent_of_key(agent_key)
    # 2. Check the characters.
    names = (requester, server, tool, session_reference, origin_reference)
    if any(has_unstorable(name) for name in names):
        raise ArrivalError(INVALID_CHARACTER)
    # 3. Look up the requester, the tool and its rules.
    user_model = get_user_model()
    try:
        found_requester = user_model._default_manager.get_by_natural_key(requester)
    except user_model.DoesNotExist:
        raise ArrivalError(UNKNOWN_REQUESTER) from None
    if found_requester.get_username() != requester:
        # A lookup that ignores case gives a name that differs from the one in
        # the handle, and the gate would then refuse the forward.
        raise ArrivalError(UNKNOWN_REQUESTER)
    allowed = found_agent.may_act_for(found_requester)
    found_tool = Tool.objects.filter(server=server, name=tool).first()
    if found_tool is None and allowed:
        raise ArrivalError(UNKNOWN_TOOL)
    call_arguments = {} if arguments is None else arguments
    rules = (
        []
        if found_tool is None
        else rules_in_force([found_tool.pk], [found_requester.pk])[found_tool.pk]
    )
    with transaction.atomic():
        # The one reading of the clock of the arrival: the day of the end date of
        # the key, of the daily limit, of the budgets and of the dates of the rules,
        # and the time that the call and its entries show.
        now = timezone.now()
        # 4. Check the arguments.
        if is_too_deep(call_arguments):
            call_arguments = {}
            refusal = ARGUMENTS_TOO_DEEP
        elif found_tool is None:
            refusal = None
        else:
            refusal = check_arguments(found_tool.arguments, call_arguments)
        if refusal == UNSTORABLE_CHARACTER or found_tool is None:
            call_arguments = visible(call_arguments)
        # 5. Lock the requester.
        # The requester row comes before the agent row, so a change of the groups
        # of a person from the user page, which holds the user row before it locks
        # the agents, does not deadlock with an arrival above the rights.
        # Of the lock cycles that ADR-004 lists under "Accepted limits", three
        # involve an arrival: the first (a right lost between this read and the
        # later one), the second (a rename on the user page against an arrival
        # within the rights) and the third (code that locks an agent row, then
        # changes the groups of a person, against an arrival above the rights of
        # that person). The ADR lists the others. Only a call above the
        # rights locks the requester (``_daily_limit_reached()``), and only a
        # requester in the list: a call outside it reads no right and takes no
        # lock of its own on the row of the person.
        if (
            allowed
            and found_tool is not None
            and not can_make_call(found_requester, found_tool)
        ):
            _lock_requester(found_requester)
        # 6. Check the agent.
        # After the checks that make the arguments storable, and before the others.
        agent_refusal = _agent_refusal(found_agent, agent_key, day_of(now))
        if agent_refusal is not None:
            refusal = agent_refusal
        # 7. Check the list of the requester.
        # Before anything that depends on the account of the requester or on the
        # call, except the checks that make the arguments storable: the agent must
        # get the answer that an unknown requester gets. The list is read
        # again under the lock of the agent, so a requester who leaves it after
        # the first read leaves no open call.
        if not allowed or not found_agent.may_act_for(found_requester):
            refusal = REQUESTER_NOT_ALLOWED
        # 8. Check that the requester is active.
        if refusal is None and not found_requester.is_active:
            refusal = INACTIVE_REQUESTER
        # 9. Check the target.
        facts = []
        versions: dict[str, str] = {}
        if refusal is None:
            refusal = target_refusal(found_requester, found_tool, call_arguments)
            if refusal is None:
                facts.append(target_fact(found_requester, found_tool, call_arguments))
                versions = target_versions(found_tool, call_arguments)
        # 10. Check the rights and the daily limit.
        rights_class = ""
        above_rights = False
        if refusal is None:
            may_call, call_fact = call_right_and_fact(found_requester, found_tool)
            facts.append(call_fact)
            above_rights = not may_call
            if above_rights and _daily_limit_reached(found_requester, now):
                refusal = DAILY_LIMIT_REACHED
        if refusal is None:
            # 11. Lock the budgets and evaluate the rules.
            rules, used_up = _lock_budgets(rules, now)
            today = day_of(now)
            accept_facts = AcceptFacts(
                to_review=found_tool.to_review,
                sends_data_out=found_tool.sends_data_out,
                approvals_needed=found_tool.approvals_needed,
                above_rights=above_rights,
                agent_without_right=has_accept_rule(rules)
                and not agent_has_right(found_agent, found_tool),
            )
            observed = observed_rules(rules, call_arguments, today, accept_facts)
            requirements = call_requirements(
                rules,
                call_arguments,
                today,
                tool_approvals=found_tool.approvals_needed,
            )
            outcome = evaluate_rules(
                rules, call_arguments, used_up, today, accept_facts
            )
            # 12. Class the call.
            if not above_rights:
                rights_class = Call.RightsClass.WITHIN
            else:
                rights_class = Call.RightsClass.ABOVE
        else:
            outcome = RuleOutcome(CallStatus.REFUSED, None, refusal)
            observed = []
            requirements = Requirements(
                level=0,
                level_source=None,
                approvals=1 if found_tool is None else found_tool.approvals_needed,
                approvals_source=None,
            )
        # 13. Store the call.
        call = _save_call(
            agent=found_agent,
            requester=found_requester,
            tool=found_tool,
            tool_name=tool,
            server_name=server,
            arguments=call_arguments,
            requester_message=requester_message,
            justification=justification,
            evidence=evidence,
            session_reference=session_reference,
            origin_reference=origin_reference,
            requester_proven=requester_proven,
            target_versions=versions,
            rights_class=rights_class,
            outcome=outcome,
            requirements=requirements,
            now=now,
        )
        _record_call(call, outcome, refusal, facts, observed)
    return call


def public_reason(code: str, tool: Tool | None) -> str:
    """Return the reason that the gate gets for a stored reason code.

    The three target codes give ``TARGET_NOT_VISIBLE``, so the gate cannot tell
    a missing record from an invisible one. So does ``DECLARATION_CHANGED``, but
    only for a tool that declares a ``target`` argument: for another tool it is
    a fact about the tool, as a removed tool is, and stays as it is. The codes
    of ``COARSE_CODES`` give ``NOT_ALLOWED``, so a key learns no state or right
    of an account: ``refusals_of()`` calls this function for them only when the
    list of the agent does not name the person whom the code is about. Any
    other code is returned as is. The audit entry keeps the stored code.
    """
    if code in (TARGET_NOT_FOUND, TARGET_NOT_DECLARED):
        return TARGET_NOT_VISIBLE
    if code == DECLARATION_CHANGED:
        declares_target = tool is not None and any(
            is_target(declared) for declared in tool.arguments.values()
        )
        return TARGET_NOT_VISIBLE if declares_target else code
    if code in COARSE_CODES:
        return NOT_ALLOWED
    return code


def refusal_of(call: Call) -> tuple[str, datetime]:
    """Return the reason that the gate gets with "no" for a refused call, and when.

    It is ``refusals_of()`` for one call: a code about a named person stays as
    it is only while the list of the agent names that person (the requester,
    or for ``NO_RIGHT_TO_DECIDE`` each person who accepted), else the
    gate gets ``NOT_ALLOWED``.

    Args:
        call: A call whose status is refused.

    Returns:
        The reason code and the time of the refusal.
    """
    return refusals_of([call])[call.pk]


def _unlisted_acceptors(coarse: dict[int, tuple[Call, AuditEntry]]) -> set[int]:
    """Return the keys of the calls whose acceptors the agent list does not all name.

    The acceptors of a call are the persons of ``approval_filter()`` for the
    fingerprint of its refusal entry, as the forward checked them; a call with
    none counts as unlisted. The calls whose code is not ``NO_RIGHT_TO_DECIDE``
    are left out. One query reads the lists of all the acceptors.
    """
    asked = {
        pk: entry.fingerprint
        for pk, (_, entry) in coarse.items()
        if entry.reason_code == NO_RIGHT_TO_DECIDE
    }
    if not asked:
        return set()
    rows = (
        approvals_of_calls(asked)
        .annotate(acceptor=F("decided_by"), agent=F("call__agent"))
        .annotate(listed=Agent.list_names("agent", "acceptor"))
        .values_list("call_id", "listed")
    )
    listed: dict[int, bool] = {}
    for pk, named in rows:
        listed[pk] = listed.get(pk, True) and named
    return {pk for pk in asked if not listed.get(pk, False)}


def refusal_entry(call: Call) -> AuditEntry | None:
    """Return the audit entry that made the call refused, or None.

    Its ``old_status`` says when: "" at the arrival, "pending" while the call waited,
    "accepted" before the call went out. A call can have lost its entries.

    Args:
        call: The call, with its ``audit_entries`` readable.
    """
    return next(
        (
            entry
            for entry in call.audit_entries.all()
            if entry.new_status == CallStatus.REFUSED
            and entry.old_status != CallStatus.REFUSED
        ),
        None,
    )


def refusals_of(calls: Iterable[Call]) -> dict[int, tuple[str, datetime]]:
    """Return the reason that the gate gets with "no" for refused calls, and when.

    The reason is always a code, so nothing that a person wrote can reach the
    agent through it. It is the code of the refused decision (the one that the
    person chose, or ``refused_by_rule``), else the code of the audit entry that
    made the call refused: the call was refused at entry or before the gate
    forwarded it. A refusal by a person stored before the codes existed has a
    text and no code, and gives ``OTHER``. The time is the one of that decision
    or entry.

    The code of an entry goes through ``public_reason()``, except a code of
    ``COARSE_CODES``: it is a fact about a person, so it stays as it is when the
    list of the agent of the call names that person, as a person or through a
    group (``Agent.list_names()``), and goes through ``public_reason()``, which
    gives ``NOT_ALLOWED``, when it does not.
    The person is the requester, except for ``NO_RIGHT_TO_DECIDE``: each person
    whose acceptance the forward checked, so the code stays only when the list
    names all of them. The list is read at each call of this function, so a
    key whose list no longer names the person learns nothing more about them.

    It reads ``call.decisions`` and ``call.audit_entries`` in memory, so a caller that
    prefetches them for many calls adds no query per call. The lists of the calls with a
    code of ``COARSE_CODES`` are read in one query, and the lists of the persons who
    accepted in one more query when a call has ``NO_RIGHT_TO_DECIDE``.

    Args:
        calls: Calls in any status, such as a page of a list; the calls that
            are not refused are left out of the result.

    Returns:
        For the primary key of each refused call, the reason code and the time
        of the refusal. A call that no decision refused and that lost its audit
        entries is left out: nothing says its reason any more.
    """
    refusals: dict[int, tuple[str, datetime]] = {}
    coarse: dict[int, tuple[Call, AuditEntry]] = {}
    for call in calls:
        if call.status != CallStatus.REFUSED:
            continue
        refused = [
            decision
            for decision in call.decisions.all()
            if decision.outcome == Decision.Outcome.REFUSED
        ]
        if refused:
            last = refused[-1]
            by_rule = last.decided_by_id is None
            code = last.reason if by_rule else last.reason_code or OTHER
            refusals[call.pk] = code, last.decided_at
            continue
        entry = refusal_entry(call)
        if entry is None:
            continue
        if entry.reason_code in COARSE_CODES:
            coarse[call.pk] = call, entry
        else:
            reason = public_reason(entry.reason_code, call.tool)
            refusals[call.pk] = reason, entry.created_at
    if coarse:
        listed = (
            Call.objects.filter(pk__in=coarse)
            .annotate(requester_listed=Agent.list_names("agent", "requester"))
            .values_list("pk", "requester_listed")
        )
        unlisted_acceptors = _unlisted_acceptors(coarse)
        for pk, requester_listed in listed:
            call, entry = coarse[pk]
            code = entry.reason_code
            if code == NO_RIGHT_TO_DECIDE:
                named = pk not in unlisted_acceptors
            else:
                named = requester_listed
            reason = code if named else public_reason(code, call.tool)
            refusals[pk] = reason, entry.created_at
    return refusals
