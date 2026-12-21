"""A helper for the tests that wait for another thread or process."""

import time


def wait_until(condition):
    """Return the first true result of ``condition``; fail after 15 seconds."""
    deadline = time.monotonic() + 15
    while not (result := condition()):
        assert time.monotonic() < deadline, "the condition did not hold in time"
        time.sleep(0.02)
    return result
