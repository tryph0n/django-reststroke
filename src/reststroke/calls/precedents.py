"""The accepted calls that already had a value of a call that waits.

A value has a precedent when a call to the same tool with this value was accepted
before the waiting call arrived, and when the reader may decide that call. Nothing
stores a precedent: the calls hold the answer, and it depends on the reader.

Two values are the same when PostgreSQL writes the same JSON text for them
(``jsonb``): the number 12 and the text "12" differ, and so do 1 and 1.0, two
letters of another case, and a text with a hidden character and the same text
without it. The order of the keys of an object does not count.

The query reads the stored arguments of the accepted calls and does not compute
the fingerprint of a call again. A call whose stored arguments changed in the
database after its acceptance (an edit with SQL, a restore) counts with its new
value, not with the value that the person accepted.
"""

import json
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from operator import itemgetter
from typing import NamedTuple

from django.contrib.auth.models import AbstractUser
from django.db.models import (
    Case,
    Exists,
    Expression,
    F,
    Func,
    JSONField,
    OuterRef,
    TextField,
    Value,
    When,
)
from django.db.models.functions import Cast

from reststroke.models import Call, Decision, Rule, Tool
from reststroke.rights import decidable_calls_of
from reststroke.statuses import CallStatus
from reststroke.utils.declaration import is_target


@dataclass(frozen=True)
class AcceptedTarget:
    """The newest accepted call that named the same record as a waiting call.

    Attributes:
        argument: The name of the argument, declared ``target``, that names the
            record in both calls.
        call_id: The pk of the accepted call.
        accepted_at: The time of its acceptance, the last one with several
            approvals.
    """

    argument: str
    call_id: int
    accepted_at: datetime


class _Accepted(NamedTuple):
    at: datetime
    call_id: int


class _Waiting(NamedTuple):
    call_id: int
    tool_id: int
    arrived_at: datetime
    value: str


class Precedents:
    """What the earlier accepted calls say of the calls that wait, for one reader.

    Only a call that waits and that the reader may decide gets an answer: any
    other call given is absent from each result, because the answer names what
    the reader may decide. The reader may decide a call as ``decision_refusals()``
    says, with the level that the rules in force give now, for the waiting call
    and for each earlier one. A refused, an expired and an emptied call is no
    precedent, nor is a call that still waits for one of its approvals.

    The rules and the rights are read once, when the object is made, and the calls
    at each method, with no cache: ``decide()`` makes the object under the lock of
    the call. The number of queries does not grow with the number of calls: at most
    three to make the object, then two for each method, and for
    ``accepted_targets()`` two for each target that one tool declares.
    """

    def __init__(
        self,
        reader: AbstractUser,
        calls: Collection[Call],
        rules_of_tools: Mapping[int | None, Sequence[Rule]] | None = None,
    ) -> None:
        """Read the rights of the reader on the tools of the calls.

        Args:
            reader: The person who reads the page or who decides.
            calls: The calls, as stored. It reads their ``tool``: a list of calls
                loads it with ``select_related("tool")``.
            rules_of_tools: The rules in force of the tools of the calls, when the
                caller already loaded them (``rules_in_force()``); ``None`` reads
                them now.
        """
        tools = {call.tool_id: call.tool for call in calls if call.tool is not None}
        self._call_ids = [call.pk for call in calls]
        self._compared = {
            pk: name for pk, tool in tools.items() if (name := compared_argument(tool))
        }
        self._targets = {
            pk: names for pk, tool in tools.items() if (names := _target_names(tool))
        }
        self._scope = decidable_calls_of(
            reader, self._compared.keys() | self._targets.keys(), rules_of_tools
        )
        self._read = {
            pk: self._scope.arguments_read(pk) for pk in self._scope.closing_rules
        }

    def has_precedent(self) -> dict[int, bool]:
        """Return, for each call that got an answer, whether its value has a precedent.

        Only a tool that may send data out, with a main argument in force that is
        not a ``target``, compares a value. A call that does not have the argument
        has no value to compare, and a call that the reader may not decide, that
        does not wait or that a right or a level rule left out between two reads
        gets no answer: it is not in the result. A guard reads the difference
        between "no answer" and "a precedent", and refuses the first. The precedent
        must be accepted before the call arrived, so the answer for a call does not
        change when a person accepts another call with the same value.
        """
        waiting = self._waiting(self._compared)
        oldest = self._accepted(self._compared, waiting)
        return {
            call.call_id: _before(
                oldest.get((call.tool_id, call.value)), call.arrived_at
            )
            for call in waiting
        }

    def without_precedent(self) -> set[int]:
        """Return the pks of the calls whose main argument has no precedent.

        A call with no answer (``has_precedent()``) is not in the result, as a
        call with a precedent.
        """
        return {pk for pk, found in self.has_precedent().items() if not found}

    def with_nothing_to_compare(self) -> set[int]:
        """Return the calls of ``without_precedent()`` whose tool had no accepted call.

        They are the calls for which the reader may decide no call to the tool that
        was accepted before the arrival, whatever its value. An accepted call that
        leaves the main argument out counts as an accepted call. An emptied call
        does not: as a purged one, it has no value left to compare.
        """
        waiting = self._waiting(self._compared)
        oldest = self._accepted(self._compared, waiting, any_value=True)
        return {
            call.call_id
            for call in waiting
            if not _before(oldest.get((call.tool_id, "")), call.arrived_at)
        }

    def accepted_targets(self) -> dict[int, list[AcceptedTarget]]:
        """Return, for each call, its records that an accepted call already named.

        Each argument declared ``target`` counts, for a tool that may send data
        out or not. It is compared with the same argument of the accepted calls,
        also of those accepted after the arrival, and the newest one is given. The
        order is the one of the stored declaration. A call with none is absent.
        """
        found: dict[int, list[AcceptedTarget]] = {}
        for position in range(max(map(len, self._targets.values()), default=0)):
            names = {
                tool_id: targets[position]
                for tool_id, targets in self._targets.items()
                if position < len(targets)
            }
            waiting = self._waiting(names)
            newest = self._accepted(names, waiting, newest=True)
            for call in waiting:
                accepted = newest.get((call.tool_id, call.value))
                if accepted is not None:
                    found.setdefault(call.call_id, []).append(
                        AcceptedTarget(
                            names[call.tool_id], accepted.call_id, accepted.at
                        )
                    )
        return found

    def _waiting(self, names: Mapping[int, str]) -> list[_Waiting]:
        """Return the given calls that get an answer, with the value of their argument.

        Args:
            names: The argument to read, by tool.
        """
        if not names:
            return []
        rows = (
            self._scope.stored.filter(
                pk__in=self._call_ids, tool__in=names, status=CallStatus.PENDING
            )
            .annotate(value=_value_of(names), read=self._read_by_rules(names))
            .filter(value__isnull=False)
            .values_list("read", "pk", "tool_id", "created_at", "value")
        )
        return [
            _Waiting(call_id, tool_id, arrived_at, value)
            for read, call_id, tool_id, arrived_at, value in rows
            if self._covers(tool_id, read)
        ]

    def _accepted(
        self,
        names: Mapping[int, str],
        waiting: Collection[_Waiting],
        *,
        any_value: bool = False,
        newest: bool = False,
    ) -> dict[tuple[int, str], _Accepted]:
        """Return the oldest or the newest accepted call, by tool and value.

        One query groups the accepted calls by what the answer depends on: the
        tool, the value and the arguments that a rule above the right of the reader
        reads. The groups are then tried in the order of their acceptance, up to the
        first that the reader may decide. The rules are not in the query, because
        ``call_requirements()`` is the only place that compares them.

        Args:
            names: The argument that holds the value, by tool.
            waiting: The calls whose values are looked for; with none, no query runs.
            any_value: Whether each accepted call counts, with "" for its value.
            newest: Whether to return the newest acceptance and not the oldest.
        """
        if not waiting:
            return {}
        later = Decision.objects.filter(
            call=OuterRef("pk"),
            outcome=Decision.Outcome.ACCEPTED,
            decided_at__gt=OuterRef("decisions__decided_at"),
        )
        calls = self._scope.stored.filter(
            ~Exists(later),
            tool__in=names,
            status__in=(CallStatus.ACCEPTED, CallStatus.FORWARDED),
            content_emptied_at__isnull=True,
            decisions__outcome=Decision.Outcome.ACCEPTED,
        ).annotate(
            value=Value("", TextField()) if any_value else _value_of(names),
            read=self._read_by_rules(names),
            accepted_at=F("decisions__decided_at"),
        )
        if not any_value:
            calls = calls.filter(value__in={call.value for call in waiting})
        order = ("-accepted_at", "-pk") if newest else ("accepted_at", "pk")
        rows = (
            calls.order_by("tool_id", "value", "read", *order)
            .distinct("tool_id", "value", "read")
            .values_list("accepted_at", "pk", "tool_id", "value", "read")
        )
        found: dict[tuple[int, str], _Accepted] = {}
        for at, call_id, tool_id, value, read in sorted(
            rows, key=itemgetter(0, 1), reverse=newest
        ):
            if (tool_id, value) not in found and self._covers(tool_id, read):
                found[tool_id, value] = _Accepted(at, call_id)
        return found

    def _read_by_rules(self, names: Mapping[int, str]) -> Expression:
        """Return the arguments that the closing rules read, as an array of JSON texts."""
        return Case(
            *(
                When(
                    tool=tool_id,
                    then=Func(
                        *map(_json_text, arguments),
                        function="jsonb_build_array",
                        output_field=JSONField(),
                    ),
                )
                for tool_id, arguments in self._read.items()
                if tool_id in names
            ),
            default=Value([], JSONField()),
        )

    def _covers(self, tool_id: int, read: list[str | None]) -> bool:
        """Return whether no rule in force closes the call to the reader.

        Args:
            tool_id: The tool of the call.
            read: Its value of ``_read_by_rules()``.
        """
        names = self._read.get(tool_id, ())
        arguments = {
            name: json.loads(text)
            for name, text in zip(names, read, strict=True)
            if text is not None
        }
        return self._scope.covers(tool_id, arguments)


def compared_argument(tool: Tool) -> str:
    """Return the argument whose value needs a precedent, or "" when none does."""
    name = tool.main_argument_in_force
    return name if tool.sends_data_out and name not in _target_names(tool) else ""


def _target_names(tool: Tool) -> list[str]:
    """Return the arguments declared ``target``; a broken part of the declaration has none."""
    declared = tool.arguments if isinstance(tool.arguments, dict) else {}
    return [
        name
        for name, argument in declared.items()
        if isinstance(argument, dict) and is_target(argument)
    ]


def _before(accepted: _Accepted | None, moment: datetime) -> bool:
    return accepted is not None and accepted.at < moment


def _json_text(argument: str) -> Expression:
    """Return the JSON text of an argument of the call, NULL when the call has none."""
    # Not a key transform of Django: it reads a name of digits as an index.
    found = Func(
        F("arguments"),
        Value(argument, TextField()),
        function="jsonb_extract_path",
        output_field=JSONField(),
    )
    return Cast(found, TextField())


def _value_of(names: Mapping[int, str]) -> Expression:
    """Return the JSON text of the argument that ``names`` gives for the tool of the call."""
    return Case(
        *(When(tool=tool_id, then=_json_text(name)) for tool_id, name in names.items()),
        output_field=TextField(),
    )
