"""The signals that tell a host that a call waits for a person, that its deadline is near, and that it ended with "no"."""

from collections.abc import Iterable

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import transaction
from django.dispatch import Signal

from reststroke.models import Call, NotificationChoice
from reststroke.utils.codes import AGENT_DISABLED, AGENT_KEY_ENDED, DEADLINE_PASSED

call_waiting = Signal()
"""Sent when a call starts to wait for a person, after the commit.

The sender is ``reststroke.models.Call``. The values are ``call_id`` (the
identifier of the call, as text), ``server`` and ``tool`` (the server and the
name of its tool, as the agent gave them) and ``deadline`` (a ``datetime``: the
time after which the call is refused). It gives no argument value and no text
of the agent, so a receiver that copies what it gets into a message sends none
of them out.

It is sent at each change of a call to pending: at its arrival, and when the
forward finds an accepted call changed and the call waits again. A call that a
rule accepts or refuses, and a call refused at entry, sends none. It is sent
with ``send_robust()``: a receiver that raises an error changes nothing, the
other receivers still run, and the error goes to the log ``django.dispatch``.
A receiver runs in the request of the gate, which takes a late answer as "no":
move slow work out of it. To get the persons who may decide the call, see
``reststroke.rights.deciders_of()``.
"""

call_deadline_near = Signal()
"""Sent once for a call that waits for a person, when its deadline is near.

The sender is ``reststroke.models.Call`` and the values are those of
``call_waiting``: ``call_id``, ``server``, ``tool`` and ``deadline``, and no
argument value and no text of the agent. The command ``expire_calls`` sends it,
after the commit, when the time left before the deadline is at most
``RESTSTROKE_REMINDER_SECONDS``, or when half of the waiting time has passed
when the setting is not set. A call gets at most one, also when two runs meet
it at the same time. A call that cannot be accepted any more (it changed since
it arrived, its tool was removed, or its deadline is past) gets none. It is
sent with ``send_robust()``: a receiver that raises an error stops no other
receiver, and the error goes to the log ``django.dispatch``. The command waits
for each receiver: move slow work out of it.
"""

call_refused = Signal()
"""Sent once for a call that ends with "no", after the commit.

The sender is ``reststroke.models.Call``. The values are ``call_id`` (the
identifier of the call, as text), ``server`` and ``tool`` (as the agent gave
them) and ``code`` (the stored code of the refusal: the reason code of the audit
entry that moved the call, such as ``deadline_passed``). It gives no argument
value, no text of the agent and no requester, so a receiver that copies what it
gets into a message sends none of them out. Each place that ends a call with
"no" sends it once, after the commit: the arrival (a refusal at entry, with its
stored code, or a rule, with ``refused_by_rule``), a person (the fixed code
``refused_by_person``, never the reason that the person gave), the check before
the forward (for example ``requester_right_lost``), the stop of an agent (one
signal for each open call, with ``agent_disabled``, ``agent_key_changed`` or
``requester_left_list``) and the command ``expire_calls`` (``deadline_passed``,
and ``agent_key_ended`` for each open call of an agent whose key ended; two runs
at the same time send one, because the pass locks each call, and a call that a
person refuses before the run gets none from it). The code is the
stored one, not the code that the gate gets. A call refused at entry may have no
tool: ``server`` and ``tool`` are then the names that the agent gave. A request
refused before a call exists sends ``request_refused``, not this signal; a refused attempt to decide and a call that waits
or is accepted send none. It is sent with
``send_robust()``: a receiver that raises an error changes no call, stops no
other receiver, and the error goes to the log ``django.dispatch``. Each of
these places waits for each receiver: move slow work out of it. A refusal of
several calls waits for them once for each call, up to 100 times in one request.
The setting ``RESTSTROKE_REFUSAL_SIGNAL = False`` turns it off. To get the
persons who may decide a call, see ``reststroke.rights.deciders_of()``.
"""

request_refused = Signal()
"""Sent once for a request of a known gate that the arrival refuses before a call exists.

The sender is ``reststroke.models.Call``. The values are ``code`` (the code of
the error that the gate gets: ``unsupported_media_type``, ``invalid_json``,
``invalid_field``, ``unknown_agent``, ``invalid_character``,
``unknown_requester`` or ``unknown_tool``) and ``field`` (the name of the key of
the request for ``invalid_field``, else an empty text). It gives no call
identifier, since nothing is stored, and no value of the request: no key, no
server, no tool name, no requester and no argument. It goes after the commit,
at once outside a transaction, so a host that runs each request in a
transaction (``ATOMIC_REQUESTS``) gets it when the request commits. A request
with no key of a known gate (``unknown_gate``), an answer of Django, the key
check, the outcome and the tool routes send none, and a call that arrives sends
none. It is sent with ``send_robust()``: a receiver that raises an error
changes nothing, the gate gets the same answer, the other receivers still run,
and the error goes to the log ``django.dispatch``. The receivers run in the
request of the gate: move slow work out of them.
``RESTSTROKE_REFUSAL_SIGNAL = False`` turns it off.
"""


def _identity(call: Call) -> dict[str, object]:
    """Return the values that all the signals give for ``call``."""
    return {
        "call_id": str(call.pk),
        "server": call.server_name,
        "tool": call.tool_name,
    }


def _values(call: Call) -> dict[str, object]:
    """Return the values that the two signals of a waiting call give."""
    return {**_identity(call), "deadline": call.deadline}


def send_call_waiting(call: Call) -> None:
    """Send ``call_waiting`` for the pending call when the transaction commits.

    Outside a transaction it sends at once. In a transaction that rolls back, it
    sends nothing.
    """
    values = _values(call)
    transaction.on_commit(lambda: call_waiting.send_robust(sender=Call, **values))


def send_call_deadline_near(call: Call) -> None:
    """Send ``call_deadline_near`` for the call when the transaction commits.

    In a transaction that rolls back, it sends nothing.
    """
    values = _values(call)
    transaction.on_commit(lambda: call_deadline_near.send_robust(sender=Call, **values))


def refusal_signal_is_on() -> bool:
    """Return whether ``RESTSTROKE_REFUSAL_SIGNAL`` leaves ``call_refused`` on.

    The signal is on unless the setting is ``False``.
    """
    return getattr(settings, "RESTSTROKE_REFUSAL_SIGNAL", True) is not False


def send_call_refused(call: Call, code: str) -> None:
    """Send ``call_refused`` for the call when the transaction commits.

    ``code`` is the stored code of the refusal. With the setting off, or in a
    transaction that rolls back, it sends nothing.
    """
    if not refusal_signal_is_on():
        return
    values = {**_identity(call), "code": code}
    transaction.on_commit(lambda: call_refused.send_robust(sender=Call, **values))


def send_request_refused(code: str, field: str = "") -> None:
    """Send ``request_refused`` for an error of the arrival when the transaction commits.

    ``field`` is the name of the key of the request for ``invalid_field``. With
    the setting off, or in a transaction that rolls back, it sends nothing.
    """
    if not refusal_signal_is_on():
        return
    transaction.on_commit(
        lambda: request_refused.send_robust(sender=Call, code=code, field=field)
    )


EVENT_CALL_WAITING = "call_waiting"
EVENT_DEADLINE_NEAR = "call_deadline_near"
REFUSED_EVENT_PREFIX = "refused:"
DEFAULT_EVENTS = frozenset(
    {EVENT_CALL_WAITING, EVENT_DEADLINE_NEAR, REFUSED_EVENT_PREFIX + DEADLINE_PASSED}
)
"""The events of a person who stored no choice.

A call that starts to wait, the reminder and the refusal at the deadline: the
messages that the demo sent before the choice existed.
"""


def refused_event(code: str) -> str:
    """Return the stored event name of a refusal with this code.

    The name stays the same in later versions, because rows of the database
    keep it.
    """
    return REFUSED_EVENT_PREFIX + code


def refusal_codes() -> tuple[str, ...]:
    """Return the codes that ``call_refused`` can give, in a fixed order.

    This is the one list that the notification choices use, so a code that a
    later change adds here becomes a choice. A test fails when a stored reason
    code is neither in this list nor named there as no refusal. The codes of
    ``request_refused`` are not choices: that signal comes before any call
    exists, so no person may decide it.
    """
    from reststroke.calls.arrivals import (
        ARGUMENTS_TOO_DEEP,
        DAILY_LIMIT_REACHED,
        INACTIVE_REQUESTER,
        REQUESTER_NOT_ALLOWED,
    )
    from reststroke.calls.decisions import REFUSED_BY_PERSON
    from reststroke.rights import (
        DECLARATION_CHANGED,
        NO_RIGHT_TO_DECIDE,
        OWN_CALL_ABOVE_RIGHTS,
        OWN_CALL_RESERVED,
        REQUESTER_RIGHT_LOST,
        TARGET_CHANGED,
        TARGET_NOT_DECLARED,
        TARGET_NOT_FOUND,
        TARGET_NOT_VISIBLE,
        TOOL_REMOVED,
    )
    from reststroke.rules.evaluation import (
        REFUSED_BY_RULE,
        SEVERAL_APPROVALS,
        TOOL_TO_REVIEW,
    )
    from reststroke.statuses import AGENT_KEY_CHANGED, REQUESTER_LEFT_LIST
    from reststroke.utils.declaration import (
        CHARACTER_NOT_ALLOWED,
        MISSING_ARGUMENT,
        TEXT_TOO_LONG,
        UNEXPECTED_ARGUMENT,
        UNKNOWN_TYPE,
        UNSTORABLE_CHARACTER,
        WRONG_TYPE,
    )

    return (
        DEADLINE_PASSED,
        REFUSED_BY_PERSON,
        REFUSED_BY_RULE,
        AGENT_DISABLED,
        AGENT_KEY_CHANGED,
        AGENT_KEY_ENDED,
        REQUESTER_NOT_ALLOWED,
        REQUESTER_LEFT_LIST,
        INACTIVE_REQUESTER,
        DAILY_LIMIT_REACHED,
        ARGUMENTS_TOO_DEEP,
        UNSTORABLE_CHARACTER,
        UNEXPECTED_ARGUMENT,
        MISSING_ARGUMENT,
        WRONG_TYPE,
        UNKNOWN_TYPE,
        TEXT_TOO_LONG,
        CHARACTER_NOT_ALLOWED,
        TARGET_NOT_VISIBLE,
        TARGET_NOT_FOUND,
        TARGET_NOT_DECLARED,
        TARGET_CHANGED,
        TOOL_REMOVED,
        DECLARATION_CHANGED,
        REQUESTER_RIGHT_LOST,
        NO_RIGHT_TO_DECIDE,
        OWN_CALL_RESERVED,
        OWN_CALL_ABOVE_RIGHTS,
        TOOL_TO_REVIEW,
        SEVERAL_APPROVALS,
    )


def persons_wanting(persons: Iterable[AbstractUser], event: str) -> list[AbstractUser]:
    """Return the persons of the list who want the event, in the same order.

    ``event`` is ``EVENT_CALL_WAITING``, ``EVENT_DEADLINE_NEAR`` or
    ``refused_event(code)``. A person with a stored choice wants the event when
    the choice is "every event" (also for an event that no list names) or names
    it; a person with no stored choice wants it when it is in
    ``DEFAULT_EVENTS``. A receiver of the host asks this function before it sends
    a message: reststroke sends none, and a choice changes nothing else. One
    query reads the choices, at each call: no cache, so a changed choice counts
    at the next event.

    Args:
        persons: The candidates, for example ``reststroke.rights.deciders_of()``.
        event: The stored name of the event.

    Returns:
        The users who want it.
    """
    people = list(persons)
    stored = {
        person_id: (every_event, events)
        for person_id, every_event, events in NotificationChoice.objects.filter(
            person__in=[person.pk for person in people]
        ).values_list("person_id", "every_event", "events")
    }
    default = event in DEFAULT_EVENTS

    def wants(person: AbstractUser) -> bool:
        if person.pk not in stored:
            return default
        every_event, events = stored[person.pk]
        return every_event or event in events

    return [person for person in people if wants(person)]
