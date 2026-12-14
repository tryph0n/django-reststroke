"""The signals that tell a host that a call starts to wait for a person, and that its deadline is near."""

from django.db import transaction
from django.dispatch import Signal

from reststroke.models import Call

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


def _values(call: Call) -> dict[str, object]:
    """Return the values that both signals give for ``call``."""
    return {
        "call_id": str(call.pk),
        "server": call.server_name,
        "tool": call.tool_name,
        "deadline": call.deadline,
    }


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
