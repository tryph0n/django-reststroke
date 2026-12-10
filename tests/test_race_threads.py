import threading

import pytest
from race_threads import run_threads, start_threads


def test_a_worker_that_hangs_past_the_timeout_fails_the_helper():
    release = threading.Event()
    ended = threading.Event()

    def hang():
        release.wait(timeout=10)
        ended.set()

    try:
        with pytest.raises(AssertionError, match="still running"):
            run_threads(hang, timeout=0.2, names=("hanging",))
    finally:
        release.set()
    assert ended.wait(timeout=10)


def raise_value_error():
    raise ValueError("no race")


def call_pytest_fail():
    pytest.fail("no race")


@pytest.mark.parametrize("fail", [raise_value_error, call_pytest_fail])
def test_a_worker_that_raises_fails_the_helper(fail):
    with pytest.raises(AssertionError, match="no race"):
        run_threads(lambda: 1, fail)


def test_the_helper_returns_the_results_in_order_and_the_expected_errors():
    both_started = threading.Barrier(2, timeout=10)

    def slow():
        both_started.wait()
        return "slow"

    def refused():
        both_started.wait()
        raise KeyError("refused")

    workers = start_threads(slow, refused, expected=(KeyError,))
    first, second = workers.join()

    assert first == "slow"
    assert isinstance(second, KeyError)
