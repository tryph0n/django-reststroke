import socket

import pytest
from demo_gate_process import running_gate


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
