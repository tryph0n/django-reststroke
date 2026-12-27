"""The new_handle_secret command writes a secret that the gate accepts."""

import os
import stat
import subprocess
import sys

import pytest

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


def test_the_command_does_not_replace_a_file(tmp_path):
    path = tmp_path / "handle.secret"
    path.write_text("kept\n")

    result = run_command(path)

    assert result.returncode != 0
    assert str(path) in result.stderr
    assert path.read_text() == "kept\n"


@pytest.mark.parametrize(
    ("option", "exit_code"), [("--help", 0), ("-h", 0), ("--force", 2)]
)
def test_an_option_is_not_a_file_name(tmp_path, option, exit_code):
    result = subprocess.run(
        [sys.executable, "-m", "reststroke.gate.new_handle_secret", option],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
    )

    assert result.returncode == exit_code
    assert "usage: python -m reststroke.gate.new_handle_secret" in (
        result.stdout + result.stderr
    )
    assert list(tmp_path.iterdir()) == []
