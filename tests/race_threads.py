"""Worker threads of the race tests (#490).

A race test keeps the step that proves the race: the barrier or the event, where
the test waits on it, and the checks of the results. This module only starts the
threads, joins them, closes their database connections and reports what each one
did.
"""

import threading
from time import sleep

from django.db import connection, connections


class Workers:
    """Worker threads that have started and that ``join()`` waits for."""

    def __init__(self, targets, timeout, names, expected):
        self._timeout = timeout
        self._expected = expected
        self._outcomes = [None] * len(targets)
        names = names or [None] * len(targets)
        self._threads = [
            threading.Thread(target=self._work, args=(index, target), name=name)
            for index, (target, name) in enumerate(zip(targets, names, strict=True))
        ]

    def _work(self, index, target):
        try:
            self._outcomes[index] = target()
        except BaseException as error:  # noqa: BLE001
            self._outcomes[index] = error
        finally:
            connections.close_all()

    def start(self):
        """Start all the threads before the first join, so a barrier can fill."""
        for thread in self._threads:
            thread.start()
        return self

    def join(self):
        """Wait for the threads and return the result of each target, in order.

        Fails when a thread is still alive after its join, because ``join()``
        with a timeout also returns when the thread still runs. Fails too when a
        worker raised an error that is not in ``expected``: a worker that raises
        means that the race did not happen. An expected error is returned in
        place of the result.
        """
        for thread in self._threads:
            thread.join(timeout=self._timeout)
        running = [thread.name for thread in self._threads if thread.is_alive()]
        if running:
            raise AssertionError(
                f"threads still running after {self._timeout} s: {running}"
            )
        unexpected = [
            (thread.name, outcome)
            for thread, outcome in zip(self._threads, self._outcomes, strict=True)
            if isinstance(outcome, BaseException)
            and not isinstance(outcome, self._expected)
        ]
        if unexpected:
            name, error = unexpected[0]
            raise AssertionError(f"thread {name} raised {error!r}") from error
        return self._outcomes


def start_threads(*targets, timeout=10, names=None, expected=()):
    """Start one thread for each target, a function with no argument.

    Args:
        *targets: The functions to run, each in its own thread.
        timeout: Seconds that ``join()`` waits for each thread.
        names: Optional thread names, one for each target.
        expected: Types of error that a target may raise; ``join()`` returns them.

    Returns:
        The started ``Workers``; call ``join()`` to get the results.
    """
    return Workers(targets, timeout, names, tuple(expected)).start()


def run_threads(*targets, timeout=10, names=None, expected=()):
    """Run the targets at once, wait for them and return their results in order.

    See ``start_threads`` for the arguments and ``Workers.join`` for the failures.
    """
    return start_threads(
        *targets, timeout=timeout, names=names, expected=expected
    ).join()


def a_connection_waits_for_a_lock(connections_waiting=1):
    """Return whether other connections of this database wait for a lock.

    Polls for up to 5 s, so a test proves the wait before it frees the lock.

    Args:
        connections_waiting: How many connections must wait.
    """
    with connection.cursor() as cursor:
        for _ in range(500):
            # pg_stat_activity keeps one snapshot for a whole transaction.
            cursor.execute("SELECT pg_stat_clear_snapshot()")
            cursor.execute(
                "SELECT count(DISTINCT l.pid) FROM pg_locks l"
                " JOIN pg_stat_activity a ON a.pid = l.pid"
                " WHERE NOT l.granted AND l.pid <> pg_backend_pid()"
                " AND a.datname = current_database()"
            )
            if cursor.fetchone()[0] >= connections_waiting:
                return True
            sleep(0.01)
    return False
