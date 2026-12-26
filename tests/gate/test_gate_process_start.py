import socket

import pytest
from gate_process import running_gate
from gate_servers import worker_port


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
    [("gw0", 10000, 10399), ("gw3", 11200, 11599)],
    ids=["first-worker", "fourth-worker"],
)
def test_the_port_of_a_process_comes_from_the_range_of_its_worker(
    monkeypatch, worker, first, last
):
    monkeypatch.setenv("PYTEST_XDIST_WORKER", worker)

    ports = {worker_port() for _ in range(5)}

    assert len(ports) == 5
    assert all(first <= port <= last for port in ports)
