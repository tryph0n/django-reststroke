import itertools
import socket

import demo_gate_process
import pytest
from demo_gate_process import running_gate, worker_port


def test_a_gate_process_fails_at_the_start_and_names_the_port_that_another_process_holds(
    tmp_path,
):
    with socket.socket() as holder:
        holder.bind(("127.0.0.1", 0))
        holder.listen()
        port = holder.getsockname()[1]

        with (
            pytest.raises(RuntimeError, match=f"port {port} is taken"),
            running_gate(tmp_path, "http://unused", None, None, port=port),
        ):
            pytest.fail("the gate process started on a port that is held")


@pytest.mark.parametrize(
    ("worker", "first", "last"),
    [(None, 10000, 10399), ("gw3", 11200, 11599)],
    ids=["serial-run", "fourth-worker"],
)
def test_the_port_of_a_process_comes_from_the_range_of_its_worker(
    monkeypatch, worker, first, last
):
    if worker is None:
        monkeypatch.delenv("PYTEST_XDIST_WORKER", raising=False)
    else:
        monkeypatch.setenv("PYTEST_XDIST_WORKER", worker)

    ports = {worker_port() for _ in range(5)}

    assert len(ports) == 5
    assert all(first <= port <= last for port in ports)


def test_a_port_that_something_holds_is_skipped(monkeypatch):
    port = worker_port()
    monkeypatch.setattr(
        demo_gate_process,
        "_issued",
        itertools.count(port - demo_gate_process.FIRST_WORKER_PORT),
    )
    with socket.socket() as holder:
        holder.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        holder.bind(("127.0.0.1", port))
        holder.listen()

        assert worker_port() != port


def test_a_worker_whose_range_passes_the_system_range_is_refused(monkeypatch):
    monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw56")

    with pytest.raises(RuntimeError, match="gw56"):
        worker_port()
