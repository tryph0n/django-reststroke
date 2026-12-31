"""The rights of the people to decide the calls to a tool and to write its rules."""

import copy
import logging
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from enum import Enum

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AbstractUser
from django.db import transaction
from django.db.models import (
    BooleanField,
    Count,
    Expression,
    ExpressionWrapper,
    F,
    Func,
    JSONField,
    Max,
    Min,
    Q,
    QuerySet,
    TextField,
    Value,
)
from django.db.models.functions import Cast, Coalesce
from django.utils import timezone
from django.utils.module_loading import import_string

from reststroke.models import (
    Agent,
    AgentToolRight,
    Call,
    CallRight,
    DecisionRight,
    OwnCallRight,
    Rule,
    RuleRight,
    Tool,
)
from reststroke.rules.evaluation import call_requirements
from reststroke.rules.in_force import (
    arguments_of_levels,
    levels_given,
    requirements_now,
    rules_in_force,
)
from reststroke.utils.days import day_of
from reststroke.utils.declaration import target_arguments, target_values
from reststroke.utils.log_fields import (
    Event,
    log_fields,
)

logger = logging.getLogger(__name__)

# A call names a record that exists and that the requester cannot see.
TARGET_NOT_VISIBLE = "target_not_visible"
# A call names a record that does not exist, as the host function says.
TARGET_NOT_FOUND = "target_not_found"
# A call names a record to a tool for which the host gave no function.
TARGET_NOT_DECLARED = "target_not_declared"
# The version of a target that the call names is not the version that the call
# stored at its arrival, or the host function cannot give one to compare.
TARGET_CHANGED = "target_changed"
# The user has no right to decide the calls to the tool of the call, or none that
# covers the sensitivity level of the call.
NO_RIGHT_TO_DECIDE = "no_right_to_decide"
# The tool reserves the decision of one's own call to a right that the user lacks.
OWN_CALL_RESERVED = "own_call_reserved"
# The call arrived above the rights of its requester: another person decides it.
OWN_CALL_ABOVE_RIGHTS = "own_call_above_rights"
# The tool of an accepted call was removed before the gate forwards it.
TOOL_REMOVED = "tool_removed"
# The declaration of the tool changed after the acceptance and the arguments of
# the call no longer match it, so its targets cannot be checked.
DECLARATION_CHANGED = "declaration_changed"
# The requester of a call within their rights lost the right to use
# the tool after the acceptance.
REQUESTER_RIGHT_LOST = "requester_right_lost"

# The codes below are facts that an audit entry keeps, not refusals: the rights
# and the superuser status of a user can change later, so the facts of a step
# cannot be found again from the rights of today.
# Only the superuser status gave the requester the right to use the
# tool: without it, the call was above their rights.
SUPERUSER_ONLY_CALL_RIGHT = "superuser_only_call_right"
# The requester had the right to use the tool only from the right to
# decide them (``can_make_call()``), with no ``CallRight``.
CALL_RIGHT_FROM_DECISION_RIGHT = "call_right_from_decision_right"
# Only the superuser status gave the person who decided the call the right to
# decide it.
SUPERUSER_ONLY_DECISION = "superuser_only_decision"
# Only the superuser status let the requester see the targets of the call: the
# function of the host refuses them to the requester without it.
SUPERUSER_ONLY_TARGET = "superuser_only_target"


def can_decide(user: AbstractUser, tool: Tool | None) -> bool:
    """Return whether the user can decide calls to the tool, of some level.

    It does not say that the user can decide a given call, whose sensitivity
    level can be above the right: ``decision_refusal()`` does.

    An inactive user cannot, nor can anyone when the tool is None (the tool was
    removed). An active superuser can decide on any tool. Else a member of a
    group with a ``DecisionRight`` on the tool can, whatever the level of the
    right. The user model needs ``is_active``, ``is_superuser`` and ``groups``
    (Django's ``PermissionsMixin``).

    The database is read at each call: no cache, so a lost right counts at once.
    """
    if not user.is_active:
        return False
    if tool is None:
        return False
    if user.is_superuser:
        return True
    return DecisionRight.objects.filter(tool=tool, group__in=user.groups.all()).exists()


def can_decide_any(user: AbstractUser) -> bool:
    """Return whether the user can decide the calls to at least one tool.

    Same rule as ``can_decide()``, for any tool: an active superuser can, and so
    can an active member of a group with a ``DecisionRight``. The database is
    read at each call: no cache, so a lost right counts at once.
    """
    if not user.is_active:
        return False
    if user.is_superuser:
        return True
    return DecisionRight.objects.filter(group__in=user.groups.all()).exists()


def may_view_calls(user: AbstractUser) -> bool:
    """Return whether the user may view the calls in the call admin.

    An active staff user with the permission ``reststroke.view_call`` or
    ``reststroke.change_call`` may, the rule of Django's
    ``ModelAdmin.has_view_permission``. The permission alone opens no page,
    because the admin lets in only staff users.
    """
    return (
        user.is_active
        and user.is_staff
        and (
            user.has_perm("reststroke.view_call")
            or user.has_perm("reststroke.change_call")
        )
    )


def call_visibility(user: AbstractUser) -> Callable[[Call], bool]:
    """Return a test that tells whether the user may see an earlier call in detail.

    An inactive user sees none. An active user sees a call when they may decide
    calls to its tool (``can_decide()``), or when they are its requester (the
    inbox page "in my name" shows it to them), or when they are staff with the
    permission ``reststroke.view_call`` or ``reststroke.change_call``
    (``may_view_calls()``: the admin shows them every call). The answer goes by
    tool, not by sensitivity level: a user whose right does not cover the level
    of an earlier call of another person sees its time, its status, who decided it
    and the reason, but not its arguments nor the details of a refusal by a person,
    because the call does not open for them (``call_access()``).

    The tools that the user may decide are read once, with one query, and the
    staff test once, so that the returned test makes no query for a call.

    Args:
        user: The reader.

    Returns:
        A function from a call to True when the user may see it.
    """
    if not user.is_active:
        return lambda call: False
    if may_view_calls(user):
        return lambda call: True
    if user.is_superuser:
        return lambda call: call.requester_id == user.pk or call.tool_id is not None
    tool_ids = set(
        DecisionRight.objects.filter(group__in=user.groups.all()).values_list(
            "tool_id", flat=True
        )
    )
    return lambda call: call.requester_id == user.pk or call.tool_id in tool_ids


def can_make_call(user: AbstractUser, tool: Tool) -> bool:
    """Return whether the user has the right to use the tool.

    Same order as ``can_decide()``. A member of a group with a ``CallRight`` on
    the tool can, and so can anyone who can decide the calls to the tool: the
    right to decide includes the right to make the call.
    """
    if not user.is_active:
        return False
    if can_decide(user, tool):
        return True
    return CallRight.objects.filter(tool=tool, group__in=user.groups.all()).exists()


def _without_superuser(user: AbstractUser) -> AbstractUser:
    """Return a copy of the user without the superuser status, for a check.

    The copy is shallow (``copy.copy()``): the user object and the database do
    not change. Its methods, such as ``has_perm()``, and a function of the host
    that filters a query by it see ``is_superuser`` False. The caches of the
    user that a superuser fills, the permissions (the ``_perm_cache``
    attributes of Django's ``ModelBackend``) and the prefetched relations, are
    not copied, so the copy reads them again.
    """
    without = copy.copy(user)
    without.is_superuser = False
    for name in list(vars(without)):
        if name.endswith("_perm_cache") or name == "_prefetched_objects_cache":
            delattr(without, name)
    return without


def call_right_and_fact(user: AbstractUser, tool: Tool) -> tuple[bool, str | None]:
    """Return whether the user can make calls to the tool, and the audit fact.

    The answer is the one of ``can_make_call()``. The fact comes from the same
    reads, so a right that changes between two reads cannot give a fact that
    the answer does not hold. A ``CallRight`` of one of the groups of the
    user gives no fact. Else the same check for the user without the superuser
    status tells where the right came from: ``CALL_RIGHT_FROM_DECISION_RIGHT``
    when the right to decide gives it, ``SUPERUSER_ONLY_CALL_RIGHT`` when only
    the superuser status does. A user with no right gets no fact. The database
    is read at each call: no cache.

    Args:
        user: The requester.
        tool: The tool of the call.

    Returns:
        True and the fact code or None when the user can make calls to the
        tool, else False and None.
    """
    if not user.is_active:
        return False, None
    if CallRight.objects.filter(tool=tool, group__in=user.groups.all()).exists():
        return True, None
    if can_decide(_without_superuser(user), tool):
        return True, CALL_RIGHT_FROM_DECISION_RIGHT
    if user.is_superuser:
        return True, SUPERUSER_ONLY_CALL_RIGHT
    return False, None


def agent_has_right(agent: Agent, tool: Tool) -> bool:
    """Return whether the agent has the right to call the tool."""
    return AgentToolRight.objects.filter(agent=agent, tool=tool).exists()


def target_refusal(
    user: AbstractUser, tool: Tool, arguments: Mapping[str, object]
) -> str | None:
    """Return the code of the first record that the user cannot see, or None.

    The host gives, for each tool, the function that tells who sees a record:
    ``RESTSTROKE_TARGET_VISIBILITY`` maps ``"<server>/<name>"`` to the dotted
    path of ``function(user, target)``, and ``target`` is the value of an
    argument that the declaration marks ``target``. The function returns True
    when the user can see the record, False when the record exists and the user
    cannot see it, and None when it does not exist. It must take the same path
    and the same time for the last two, because the timing must not show that a
    record exists. It must not raise: an error would give an HTTP 500 for one case and a
    refusal for the other, and so show which case it is. The codes are
    ``TARGET_NOT_VISIBLE``, ``TARGET_NOT_FOUND`` and, for a call that names a record to
    a tool with no function (a missing setting never shows that a record exists),
    ``TARGET_NOT_DECLARED``; each gives the gate ``TARGET_NOT_VISIBLE``
    (``public_reason()``). A call that names no record gives None. The call must already
    match the declaration of the tool (``check_arguments()``). The database is read at
    each call: no cache.
    """
    targets = target_values(tool.arguments, arguments)
    if not targets:
        return None
    path = getattr(settings, "RESTSTROKE_TARGET_VISIBILITY", {}).get(str(tool))
    if path is None:
        return TARGET_NOT_DECLARED
    can_see = import_string(path)
    for target in targets:
        seen = can_see(user, target)
        if seen is None:
            return TARGET_NOT_FOUND
        if seen is not True:
            return TARGET_NOT_VISIBLE
    return None


def _read_version(path: str, target: object) -> str:
    """Return the version that the function at ``path`` gives for ``target``.

    A value that is not a text raises ``TypeError``: only a text can be stored
    and compared.
    """
    version = import_string(path)(target)
    if not isinstance(version, str):
        raise TypeError("the version of a target must be a text")
    return version


def target_versions(tool: Tool, arguments: Mapping[str, object]) -> dict[str, str]:
    """Return the version of each target of the call, by name of its argument.

    The host gives, for each tool that needs it, the function that returns the
    version of a record: ``RESTSTROKE_TARGET_VERSION`` maps ``"<server>/<name>"`` to
    the dotted path of ``function(target)``, which returns a text that changes when
    the record changes in a way that matters. The result is empty when the setting
    does not name the tool, or when the call names no target, and then no function
    runs. The stored result holds only the names of the arguments and the versions,
    no value of a target, because the content of a call can be emptied.

    The call must have passed ``target_refusal()``. The function must not raise: an
    error, or a value that is not a text (``TypeError``), goes up to the caller
    (the arrival then stores nothing). The database is read at each call: no cache.
    """
    path = getattr(settings, "RESTSTROKE_TARGET_VERSION", {}).get(str(tool))
    if path is None:
        return {}
    return {
        name: _read_version(path, target)
        for name, target in target_arguments(tool.arguments, arguments).items()
    }


def target_version_refusal(call: Call, tool: Tool) -> str | None:
    """Return ``TARGET_CHANGED`` when a target changed since the arrival, else None.

    Only a tool that ``RESTSTROKE_TARGET_VERSION`` names, with a call that names a
    target, is checked. A version that cannot be compared counts as a change,
    because only an equal version proves that the target did not change: an error of
    the function, a value that is not a text, or a target with no stored version
    (the call arrived before the setting named the tool). The function runs in a
    savepoint, so a database error does not break the transaction of the forward,
    and no error goes up: a log line gives the tool and the type of the error, with
    no value. The requester must see each target (``target_refusal()`` gives None).
    """
    stored = call.target_versions
    try:
        with transaction.atomic():
            now = target_versions(tool, call.arguments)
    # Any error of the function of the host is a change.
    except Exception as error:  # noqa: BLE001
        _log_unreadable_version(call, tool, type(error).__name__)
        return TARGET_CHANGED
    for name, version in now.items():
        if name not in stored:
            _log_unreadable_version(call, tool, "MissingVersion")
            return TARGET_CHANGED
        if stored[name] != version:
            return TARGET_CHANGED
    return None


def _log_unreadable_version(call: Call, tool: Tool, error_type: str) -> None:
    logger.warning(
        "the version of a target of %s cannot be compared (%s): the call is refused "
        "with %s",
        tool,
        error_type,
        TARGET_CHANGED,
        extra=log_fields(
            Event.TARGET_VERSION_UNREADABLE,
            call_id=str(call.pk),
            stable_id=str(call.stable_id),
            tool=str(tool),
            error_type=error_type,
            reason_code=TARGET_CHANGED,
        ),
    )


def target_fact(
    user: AbstractUser,
    tool: Tool,
    arguments: Mapping[str, object],
    call: Call | None = None,
) -> str | None:
    """Return the fact that the audit keeps about the targets that the user sees.

    The user must see each target (``target_refusal()`` gives None). For a
    superuser, the same check runs again for a copy of the user without the
    superuser status, so the function of the host runs twice:
    ``SUPERUSER_ONLY_TARGET`` when this check refuses, else None. An error of
    the function in this second run counts as a refusal, because the same
    error for a user without the status stops the step. It does not change the
    answer of the first check: it runs in a savepoint, and a log line gives the
    tool and the type of the error.
    """
    if not user.is_superuser:
        return None
    try:
        with transaction.atomic():
            refusal = target_refusal(_without_superuser(user), tool, arguments)
    # Any error of the function of the host is a refusal.
    except Exception as error:  # noqa: BLE001
        logger.warning(
            "the target function of %s raised %s for the requester without the "
            "superuser status: the audit keeps %s",
            tool,
            type(error).__name__,
            SUPERUSER_ONLY_TARGET,
            extra=log_fields(
                Event.TARGET_FUNCTION_FAILED,
                call_id=None if call is None else str(call.pk),
                stable_id=None if call is None else str(call.stable_id),
                tool=str(tool),
                error_type=type(error).__name__,
                reason_code=SUPERUSER_ONLY_TARGET,
            ),
        )
        return SUPERUSER_ONLY_TARGET
    return None if refusal is None else SUPERUSER_ONLY_TARGET


def _tools_reserving_own_calls(
    user: AbstractUser, tool_ids: Collection[int | None]
) -> set[int]:
    """Return the tools on which the user may not decide their own calls.

    A superuser may on every tool. A tool with no ``OwnCallRight`` row reserves
    nothing. Else the user needs a group with such a row. This does not check
    the right to decide the calls to the tool. One query, whatever the number of
    tools.
    """
    if user.is_superuser:
        return set()
    return set(
        OwnCallRight.objects.filter(tool__in=tool_ids)
        .values("tool")
        .annotate(held=Count("pk", filter=Q(group__in=user.groups.all())))
        .filter(held=0)
        .values_list("tool", flat=True)
    )


def covering_rights(
    call: Call, rules: Sequence[Rule] | None = None
) -> QuerySet[DecisionRight]:
    """Return the rights to decide that cover the call: its tool and its level.

    The level is the one of ``requirements_now()``: the larger of the stored
    level and of the level that the rules in force give now. A call whose tool
    was removed has none.

    Args:
        call: The call, as stored.
        rules: The rules in force of its tool, when the caller already loaded
            them; ``None`` reads them now.
    """
    return rights_covering(call.tool_id, requirements_now(call, rules).level)


def rights_covering(tool_id: int | None, level: int) -> QuerySet[DecisionRight]:
    """Return the rights to decide on the tool whose level is at least ``level``.

    A removed tool (``None``) has none. ``decision_refusals()`` makes the same
    comparison for one person and many calls, on the highest level that the
    person holds on each tool.
    """
    return DecisionRight.objects.filter(tool=tool_id, level__gte=level)


def members_of(rights: QuerySet[DecisionRight]) -> QuerySet[AbstractUser]:
    """Return the active members of the groups of the rights, each once.

    A person in two of the groups comes once. A superuser is a member like
    another: the callers that leave superusers out filter them.
    """
    return (
        get_user_model()
        ._default_manager.filter(
            is_active=True, groups__reststroke_decision_rights__in=rights
        )
        .distinct()
    )


def persons_who_may_decide(tool_id: int | None, level: int) -> int:
    """Return how many persons hold a right on the tool that covers the level.

    They are the active members of the groups of ``rights_covering()``, each
    counted once, superusers left out: a superuser decides every call, so the
    notice on a number of approvals does not count them as the persons that the
    rule can rely on. It feeds a notice, not a check: the members of a group
    change at any time.

    Args:
        tool_id: The pk of the tool; ``None`` for a removed tool, which has no right.
        level: The sensitivity level of the calls.
    """
    rights = rights_covering(tool_id, level)
    return members_of(rights).filter(is_superuser=False).count()


def only_a_superuser_decides(tool: Tool, level: int) -> bool:
    """Return whether the level is above 0 and no right on the tool covers it.

    The calls that a rule of this level covers can then be decided by a
    superuser only. It feeds a notice on the page that activates a text,
    not a check: ``decision_refusal()`` decides each call.

    Args:
        tool: The tool of the rule.
        level: The sensitivity level that the text gives.
    """
    return level > 0 and not rights_covering(tool.pk, level).exists()


def decision_refusal(
    user: AbstractUser, call: Call, rules: Sequence[Rule] | None = None
) -> str | None:
    """Return the reason code that bars the user from deciding the call, or None.

    It is ``decision_refusals()`` for one call. ``decide()``, the forward, the
    inbox and the admin all use this, so what a page shows is what the decision
    allows.

    The rules and the rights are read at each call, with no cache. ``decide()``
    and the forward ask after they took the lock of the call, and each statement
    reads what is committed at that time: so a rule activated while they waited
    for the lock counts.

    Args:
        user: The person who would decide.
        call: The call, as stored.
        rules: The rules in force of its tool, when the caller asks for many
            persons or many calls and loaded them once (``rules_in_force()``);
            ``None`` reads them now. The stored level of the call counts in both
            cases, so it takes rules and not a level.
    """
    rules_of_tools = None if rules is None else {call.tool_id: rules}
    return decision_refusals(user, [call], rules_of_tools)[call.pk]


def decision_refusals(
    user: AbstractUser,
    calls: Collection[Call],
    rules_of_tools: Mapping[int | None, Sequence[Rule]] | None = None,
) -> dict[int, str | None]:
    """Return, for each call, the code that bars the user from deciding it, or None.

    ``NO_RIGHT_TO_DECIDE`` when the user is inactive, when the tool of the call
    was removed, or when no group of the user has a right that covers the tool
    and the level of the call (``covering_rights()``); a superuser needs no
    right and decides every level. Else, when the user is the requester,
    ``OWN_CALL_ABOVE_RIGHTS`` for a call that arrived above their rights (a
    right to decide that they got after the arrival does not change the class),
    or ``OWN_CALL_RESERVED`` when the tool reserves the decision of one's
    own call to a right that they lack. The status and the fingerprint of the
    call are not checked here.

    It runs at most three queries, whatever the number of calls: the rules in
    force of their tools, the rights of the user, and the tools that reserve the
    decision of one's own call when a call is the user's own. No cache.
    ``decidable_calls_of()`` gives the same rule to a query over calls that are too
    many to load: a change here needs the same change there.

    Args:
        user: The person who would decide.
        calls: The calls, as stored. It reads their ``tool``: a list of calls
            loads it with ``select_related("tool")``.
        rules_of_tools: The rules in force of the tools of the calls, when the
            caller already loaded them (``rules_in_force()``); ``None`` reads
            them now.

    Returns:
        The code or None, by pk of the call.
    """
    if not user.is_active:
        return {call.pk: NO_RIGHT_TO_DECIDE for call in calls}
    covered = _covered_calls(user, calls, rules_of_tools)
    own_tools = {call.tool_id for call in calls if call.requester_id == user.pk}
    reserved = _tools_reserving_own_calls(user, own_tools) if own_tools else set()

    def refusal(call: Call) -> str | None:
        if call.pk not in covered:
            return NO_RIGHT_TO_DECIDE
        if call.requester_id != user.pk:
            return None
        if call.rights_class == Call.RightsClass.ABOVE:
            return OWN_CALL_ABOVE_RIGHTS
        return OWN_CALL_RESERVED if call.tool_id in reserved else None

    return {call.pk: refusal(call) for call in calls}


def _highest_levels(user: AbstractUser, tool_ids: Collection[int]) -> dict[int, int]:
    """Return the highest level that the rights of the user cover, by tool.

    A tool on which the user has no right is absent. The superuser status plays
    no part: a superuser needs no right.
    """
    return dict(
        DecisionRight.objects.filter(tool__in=tool_ids, group__in=user.groups.all())
        .values("tool")
        .annotate(highest=Max("level"))
        .values_list("tool", "highest")
    )


def _covered_calls(
    user: AbstractUser,
    calls: Collection[Call],
    rules_of_tools: Mapping[int | None, Sequence[Rule]] | None,
) -> set[int]:
    """Return the pks of the calls whose tool and level a right of the user covers.

    The level is the one of ``requirements_now()``. A superuser covers each call
    whose tool is not removed.
    """
    with_tool = [call for call in calls if call.tool_id is not None]
    if user.is_superuser:
        return {call.pk for call in with_tool}
    tool_ids = {call.tool_id for call in with_tool}
    if rules_of_tools is None:
        rules_of_tools = rules_in_force(tool_ids)
    highest = _highest_levels(user, tool_ids)
    return {
        call.pk
        for call in with_tool
        if call.tool_id in highest
        and requirements_now(call, rules_of_tools[call.tool_id]).level
        <= highest[call.tool_id]
    }


@dataclass(frozen=True)
class DecidableCalls:
    """The calls of some tools that a person may decide, for a query over many calls.

    It gives the answer of ``decision_refusals()`` for calls that are too many to
    load. A call is one that the person may decide when it is in ``stored`` and
    ``covers()`` is True for its tool and its arguments. The two parts are apart
    because the database holds the level of a call at its arrival, and only the
    rules in force give the one of today (``requirements_now()``).

    Attributes:
        stored: The calls that the person may decide by what the database holds:
            their tool, their level at the arrival, and the limits on one's own
            calls. No status is checked.
        closing_rules: For each tool, the rules that decide today and give a level
            above the right of the person. A tool with none is absent: each of
            its calls in ``stored`` is then one that the person may decide.
        today: The day on which the rules decide.
    """

    stored: QuerySet[Call]
    closing_rules: Mapping[int, Sequence[Rule]]
    today: date

    def arguments_read(self, tool_id: int) -> list[str]:
        """Return the arguments that ``covers()`` needs for the tool, each once."""
        rules = self.closing_rules.get(tool_id, ())
        return sorted({rule.in_force.argument for rule in rules} - {""})

    def covers(self, tool_id: int, arguments: dict[str, object]) -> bool:
        """Return whether no rule in force puts such a call above the right.

        Args:
            tool_id: The tool of the call.
            arguments: The arguments of the call, at least those of
                ``arguments_read()`` that it has.
        """
        rules = self.closing_rules.get(tool_id, ())
        found = call_requirements(rules, arguments, self.today, tool_approvals=1)
        return found.level == 0


def decidable_calls_of(
    user: AbstractUser,
    tool_ids: Collection[int],
    rules_of_tools: Mapping[int | None, Sequence[Rule]] | None = None,
) -> DecidableCalls:
    """Return the calls of the tools that the user may decide, not loaded.

    It is the rule of ``decision_refusals()`` in a form that a query can use: a
    change of one of the two needs the same change in the other. It runs at most
    three queries, whatever the number of calls: the rules in force of the tools,
    the rights of the user, and the tools that reserve the decision of one's own
    call. No cache.

    Args:
        user: The person who would decide.
        tool_ids: The pks of the tools.
        rules_of_tools: The rules in force of the tools, when the caller already
            loaded them (``rules_in_force()``); ``None`` reads them now.
    """
    today = day_of(timezone.now())
    if not user.is_active:
        return DecidableCalls(Call.objects.none(), {}, today)
    closing: dict[int, list[Rule]] = {}
    if user.is_superuser:
        covered = Q(tool__in=tool_ids)
    else:
        highest = _highest_levels(user, tool_ids)
        covered = Q(pk__in=[])
        for level in set(highest.values()):
            tools = [tool_id for tool_id, held in highest.items() if held == level]
            covered |= Q(tool__in=tools, level__lte=level)
        if rules_of_tools is None:
            rules_of_tools = rules_in_force(highest)
        for tool_id, held in highest.items():
            above = [
                rule
                for rule in rules_of_tools[tool_id]
                if any(level > held for level in levels_given([rule], today))
            ]
            if above:
                closing[tool_id] = above
    barred = Q(rights_class=Call.RightsClass.ABOVE) | Q(
        tool__in=_tools_reserving_own_calls(user, tool_ids)
    )
    stored = Call.objects.filter(covered).exclude(barred, requester=user)
    return DecidableCalls(stored, closing, today)


class CallAccess(Enum):
    """The right by which a person may open a call (``call_access()``).

    Attributes:
        DECIDES: The decision page of the call opens for the person.
        REQUESTER: The person made the call, and may not decide it: a page that
            decides nothing opens for them, whatever the level of the call.
        STAFF: The person is staff who may view the calls in the admin, and has
            neither right above.
    """

    DECIDES = "decides"
    REQUESTER = "requester"
    STAFF = "staff"


def call_access(
    user: AbstractUser,
    calls: Collection[Call],
    rules_of_tools: Mapping[int | None, Sequence[Rule]] | None = None,
) -> dict[int, CallAccess | None]:
    """Return, for each call, the right by which the user may open it, or None.

    The one answer to "may this person open this call". A person who may open a
    call reads what it sends and the details that a person wrote with a refusal. A
    requester who may not decide it reads no more than the page that is made for them
    (``reststroke.pages.requester_page``).
    ``call_visibility()`` answers another question: it goes by tool, and shows
    that a call exists to a person who may not open it.

    The first right that holds is the answer, in the order of ``CallAccess``:
    the user may decide the call with the level in force now
    (``decision_refusals()``), or is its requester, or may view the calls in the
    admin (``may_view_calls()``). A page about what a person may decide needs
    only the first one. An inactive user opens no call. The status of the call
    plays no part.

    The queries are those of ``decision_refusals()`` and the permissions of the
    user, whatever the number of calls. No cache of its own.

    Args:
        user: The reader.
        calls: The calls, as stored, with their ``tool`` loaded.
        rules_of_tools: The one of ``decision_refusals()``.

    Returns:
        The right or None, by pk of the call.
    """
    if not user.is_active:
        return {call.pk: None for call in calls}
    refusals = decision_refusals(user, calls, rules_of_tools)
    other = CallAccess.STAFF if may_view_calls(user) else None

    def access(call: Call) -> CallAccess | None:
        if refusals[call.pk] is None:
            return CallAccess.DECIDES
        return CallAccess.REQUESTER if call.requester_id == user.pk else other

    return {call.pk: access(call) for call in calls}


def opens_in_inbox(access: CallAccess | None) -> bool:
    """Return whether the page of a call opens in the inbox for this right.

    A person who may decide the call and its requester each get their page at the one
    address of the call. Staff who only view the calls in the admin read the call
    there, not in the inbox, so a list gives them no link.

    Args:
        access: The right of the reader to the call (``call_access()``).
    """
    return access in (CallAccess.DECIDES, CallAccess.REQUESTER)


def _json_text(argument: str) -> Expression:
    """Return the JSON text of an argument of a call, empty when the call has none.

    The JSON text keeps the number 1 and the text "1" apart, as the rules do. It
    is never empty for a value, and has no raw line break: JSON escapes them.
    """
    # Not a key transform of Django: it reads a name of digits as an index.
    found = Func(
        F("arguments"),
        Value(argument, TextField()),
        function="jsonb_extract_path",
        output_field=JSONField(),
    )
    return Coalesce(Cast(found, TextField()), Value(""))


def calls_open_to(
    user: AbstractUser, tool: Tool, *, most_groups: int
) -> QuerySet[Call] | None:
    """Return the calls to the tool that the user may open, for a query over many calls.

    The answer is the one of ``call_access()``, which decides here too. It reads
    few facts of a call that can close it: its stored level, whether the user is
    its requester, and the arguments that a rule reads today to give a level above
    the one that the user covers (``arguments_of_levels()``). Staff who may view
    the calls open each of them, so no argument counts for them. The class of a
    call changes the right by which its requester opens it, not whether it opens.
    So this groups the calls by these facts, asks ``call_access()`` for one call
    of each group, and keeps the groups that open. When one more fact of a call
    can close it, the fact goes in the groups too. A call that arrives after the
    groups were read is left out when its facts are in none of them.

    The number of queries does not grow with the calls. The time grows with the
    number of groups, so with the different values of an argument that such a
    rule reads: an amount can make one group for each call.

    Args:
        user: The reader.
        tool: The tool.
        most_groups: The number of groups above which it gives up.

    Returns:
        The calls, or None when there are more groups than ``most_groups``.
    """
    # One read of the rules: with a second one, a rule activated in between could
    # give a level by an argument that the groups do not hold.
    rules_of_tools = rules_in_force([tool.pk])
    names = []
    if not may_view_calls(user):
        names = arguments_of_levels(
            rules_of_tools[tool.pk],
            day_of(timezone.now()),
            above=_highest_levels(user, [tool.pk]).get(tool.pk, 0),
        )
    # One line for each fact. A JSON array of them takes twice the time.
    facts = Func(
        Value("\n"),
        F("level"),
        ExpressionWrapper(Q(requester=user.pk), BooleanField()),
        *map(_json_text, names),
        function="concat_ws",
        output_field=TextField(),
    )
    calls = Call.objects.filter(tool=tool)
    groups = calls.annotate(facts=facts).order_by().values("facts")
    examples_of = groups.annotate(pk=Min("pk")).values_list("pk", "facts")
    facts_of = dict(examples_of[: most_groups + 1])
    if len(facts_of) > most_groups:
        return None
    examples = calls.filter(pk__in=facts_of).defer(
        "requester_message", "justification", "evidence"
    )
    for call in examples:
        call.tool = tool
    access = call_access(user, examples, rules_of_tools)
    opened = [facts_of[pk] for pk, right in access.items() if right is not None]
    return calls.alias(facts=facts).filter(facts__in=opened)


def may_stop_agent(user: AbstractUser, call: Call) -> bool:
    """Return whether the user may stop the agent of the call from the inbox.

    The user must hold the permission ``reststroke.stop_agent`` and be allowed
    to decide the call (``decision_refusal()`` gives None), so the right counts
    for each agent whose call the user may decide, and for no other. The
    permission is Django's own, with its cache on the user object. The state of
    the agent plays no part here.
    """
    return (
        user.has_perm("reststroke.stop_agent") and decision_refusal(user, call) is None
    )


def decision_fact(
    user: AbstractUser, call: Call, rules: Sequence[Rule] | None = None
) -> str | None:
    """Return the fact that the audit keeps about the right of the user to decide.

    The user must be allowed to decide the call (``decision_refusal()`` gives
    None). ``SUPERUSER_ONLY_DECISION`` when the same check for the user without
    the superuser status bars them, for example a superuser whose groups have no
    right that covers the level of the call; else None. ``rules`` is the one of
    ``decision_refusal()``. The database is read at each call: no cache.
    """
    if (
        user.is_superuser
        and decision_refusal(_without_superuser(user), call, rules) is not None
    ):
        return SUPERUSER_ONLY_DECISION
    return None


def deciders_of(call_id: str) -> list[AbstractUser]:
    """Return the persons who may decide the call, as of now.

    It checks no status: for a call that no longer waits, such as one that
    ``expire_calls`` expired, it gives the persons with the right to decide it
    now.

    They are the active members of the groups with a ``DecisionRight`` that
    covers the call, its tool and its sensitivity level now
    (``covering_rights()``), except a requester whom ``decision_refusal()`` bars
    from their own call. A superuser counts only as a member of such a group:
    the decision view names superusers apart, so an empty list means that only a
    superuser may decide. A call whose tool was removed, or that does not
    exist, has none. The database is read at each call: no cache, and the check
    is the one of the decision.

    Args:
        call_id: The identifier of the call, as ``call_waiting`` or
            ``call_refused`` gives it.

    Returns:
        The users, in the order of their keys.
    """
    try:
        call = Call.objects.select_related("tool").get(pk=call_id)
    except (Call.DoesNotExist, ValueError):
        return []
    if call.tool is None:
        return []
    rules = rules_in_force([call.tool_id])[call.tool_id]
    members = members_of(covering_rights(call, rules)).order_by("pk")
    return [user for user in members if decision_refusal(user, call, rules) is None]


def can_write_rules(user: AbstractUser, tool: Tool | None) -> bool:
    """Return whether the user can write the rules on the tool.

    Same order as ``can_decide()``, with ``RuleRight``. The database is read at
    each call: no cache, so a lost right counts at once.
    """
    if not user.is_active:
        return False
    if tool is None:
        return False
    if user.is_superuser:
        return True
    return RuleRight.objects.filter(tool=tool, group__in=user.groups.all()).exists()


def decision_tools(user: AbstractUser) -> QuerySet[Tool]:
    """Return the tools with calls that the user can decide (``can_decide()``)."""
    if not user.is_active:
        return Tool.objects.none()
    if user.is_superuser:
        return Tool.objects.all()
    return Tool.objects.filter(decision_rights__group__in=user.groups.all()).distinct()


def rule_tools(user: AbstractUser) -> QuerySet[Tool]:
    """Return the tools on which the user can write rules."""
    if not user.is_active:
        return Tool.objects.none()
    if user.is_superuser:
        return Tool.objects.all()
    return Tool.objects.filter(rule_rights__group__in=user.groups.all()).distinct()


def history_tools(user: AbstractUser) -> QuerySet[Tool]:
    """Return the tools that the user reads in the view "By tool" of "Follow-up".

    The tools whose calls the user can decide and the tools on which the user
    can write rules (``decision_tools()`` and ``rule_tools()``).
    """
    return Tool.objects.filter(
        Q(pk__in=decision_tools(user).values("pk"))
        | Q(pk__in=rule_tools(user).values("pk"))
    )


def can_read_proposals(user: AbstractUser, tool: Tool | None) -> bool:
    """Return whether the user can read the proposed rules of the tool.

    The proposals show texts of real calls, and the right to write rules opens
    no call, so the user needs both ``can_decide()`` and ``can_write_rules()``.
    """
    return can_decide(user, tool) and can_write_rules(user, tool)


def proposal_tools(user: AbstractUser) -> QuerySet[Tool]:
    """Return the tools whose proposed rules the user can read (``can_read_proposals()``)."""
    return Tool.objects.filter(pk__in=decision_tools(user).values("pk")).filter(
        pk__in=rule_tools(user).values("pk")
    )


def can_write_proposed_rule(user: AbstractUser, tool: Tool | None) -> bool:
    """Return whether the user may write a rule text from a proposal of the tool.

    The user needs ``can_read_proposals()`` and the model permission
    ``reststroke.add_rule`` that the rule admin asks for an addition: the page
    writes a rule text as the add page of the admin does, so it asks the same.
    The level of the proposals is checked apart (``covers_proposals()``).
    """
    return can_read_proposals(user, tool) and user.has_perm("reststroke.add_rule")


def covers_proposals(user: AbstractUser, tool: Tool, level: int) -> bool:
    """Return whether the user may read proposals that read calls up to ``level``.

    An active superuser may. Any other user needs a right to decide the tool
    that covers ``level`` (``rights_covering()``): a proposal groups calls, and
    a missing proposal tells that a call differs, so a user whose right is below
    the highest level among the calls read could learn an argument of a call
    that the decision page hides. This checks only the level; the user also
    needs ``can_read_proposals()``.

    Args:
        user: The user.
        tool: The tool of the proposals.
        level: The highest level now among the calls read
            (``ProposalsRead.level``).
    """
    if not user.is_active:
        return False
    if user.is_superuser:
        return True
    return rights_covering(tool.pk, level).filter(group__in=user.groups.all()).exists()


def persons_with_visible_counts(reader: AbstractUser) -> QuerySet[AbstractUser]:
    """Return the persons whose accepted and refused counts the reader may see.

    An inactive reader sees nobody. An active superuser sees every person, as in
    ``can_decide()``. Any other reader sees the members of each team that the
    reader manages (``TeamManager``), active or not, because a person who left
    the company keeps their earlier decisions. A member who is not a manager
    gets nothing of the team, and a reader who manages no team sees nobody. The members and the managers are read at each
    call: no cache, so a removed manager loses the figures at once. The members
    are those of the moment, because Django keeps no history of a group.
    """
    users = get_user_model().objects
    if not reader.is_active:
        return users.none()
    if reader.is_superuser:
        return users.all()
    return users.filter(
        groups__reststroke_team_managers__person=reader,
    ).distinct()


def persons_with_choices_for(reader: AbstractUser) -> QuerySet[AbstractUser]:
    """Return the persons whose notification choice the reader may see and change.

    An inactive reader gets nobody, also not themselves. Else the reader and the
    persons of ``persons_with_visible_counts()``: the members of each team that
    the reader manages, and every person for an active superuser. One rule says
    for whom a manager answers. The members and the managers are read at
    each call: no cache, so a removed manager loses the team at once.
    """
    users = get_user_model().objects
    if not reader.is_active:
        return users.none()
    return users.filter(
        Q(pk=reader.pk) | Q(pk__in=persons_with_visible_counts(reader).values("pk"))
    )
