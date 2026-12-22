import socket

from demo_checks.isolation import main
from demo_gate_process import closed_port


def run(*args):
    return main(list(args))


def listening():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen()
    return sock, f"127.0.0.1:{sock.getsockname()[1]}"


def test_reach_and_no_reach_follow_the_port(capsys):
    sock, open_address = listening()
    with sock:
        shut = f"127.0.0.1:{closed_port()}"

        code = run("--reach", open_address, "--no-reach", shut)

    assert code == 0
    assert capsys.readouterr().out.splitlines() == [
        f"ok reaches {open_address}",
        f"ok does not reach {shut}",
    ]


def test_no_reach_fails_on_an_open_port(capsys):
    sock, address = listening()
    with sock:
        code = run("--no-reach", address)

    assert code == 1
    assert capsys.readouterr().out == f"FAIL does not reach {address}\n"


def test_an_unknown_name_is_not_reached():
    assert run("--no-reach", "no-such-host.invalid:9") == 0
    assert run("--reach", "no-such-host.invalid:9") == 1


def test_file_and_no_file(tmp_path):
    present = tmp_path / "key"
    present.write_text("x")
    absent = tmp_path / "absent"

    assert run("--file", str(present), "--no-file", str(absent)) == 0
    assert run("--no-file", str(present)) == 1
    assert run("--file", str(absent)) == 1


def test_one_failed_check_gives_exit_code_1(tmp_path):
    present = tmp_path / "key"
    present.write_text("x")

    assert run("--file", str(present), "--no-file", str(present)) == 1
