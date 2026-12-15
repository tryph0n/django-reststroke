"""The new_handle_secret command writes a secret that the gate accepts (#527)."""

import os
import stat
import subprocess
import sys

from reststroke.gate.config import read_handle_secret


def run_command(path):
    return subprocess.run(
        [sys.executable, "-m", "reststroke.gate.new_handle_secret", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_command_writes_a_secret_that_the_gate_reads_with_mode_600(tmp_path):
    path = tmp_path / "handle.secret"

    result = run_command(path)

    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
    assert len(read_handle_secret(path)) == 32
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


def test_two_runs_make_two_secrets(tmp_path):
    run_command(tmp_path / "a")
    run_command(tmp_path / "b")

    assert read_handle_secret(tmp_path / "a") != read_handle_secret(tmp_path / "b")


def test_the_command_does_not_replace_a_file(tmp_path):
    path = tmp_path / "handle.secret"
    path.write_text("kept\n")

    result = run_command(path)

    assert result.returncode != 0
    assert str(path) in result.stderr
    assert path.read_text() == "kept\n"
