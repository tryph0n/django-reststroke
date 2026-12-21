import subprocess
import sys

import pytest
from gate_process import running_gate
from test_gate_config import write_config

FORMAT = "%(name)s|%(levelname)s|%(message)s"


def setup_toml(path, loggers=""):
    """Return a ``[logging]`` table that sends the root logger to ``path``."""
    return (
        "[logging]\n"
        "version = 1\n"
        f'formatters.plain.format = "{FORMAT}"\n'
        'handlers.file.class = "logging.FileHandler"\n'
        f'handlers.file.filename = "{path}"\n'
        'handlers.file.formatter = "plain"\n'
        'root.handlers = ["file"]\n'
        'root.level = "INFO"\n'
        f"{loggers}"
    )


def test_a_root_only_setup_holds_for_the_gate_fastmcp_and_uvicorn(
    stub, docs, web, tmp_path
):
    # The setup omits disable_existing_loggers and names no logger: the lines of
    # reststroke.gate.*, whose loggers exist from the import, and of the two
    # libraries, which set their own handlers, must still reach the root handler.
    lines_file = tmp_path / "host.log"

    with running_gate(
        tmp_path, stub.url, docs, web, extra_config=setup_toml(lines_file)
    ):
        pass

    lines = lines_file.read_text().splitlines()
    assert any(
        line.startswith("reststroke.gate.__main__|INFO|gate starting on http://")
        for line in lines
    )
    assert any(
        line.startswith("fastmcp.server.mixins.transport|INFO|Starting MCP server")
        for line in lines
    )
    assert any(
        line.startswith("uvicorn.error|INFO|Uvicorn running on") for line in lines
    )
    # The setup replaces the start setup: no second copy on standard error.
    assert not (tmp_path / "gate.log").read_text().strip()


def test_a_setup_can_route_a_library_logger_apart(stub, docs, web, tmp_path):
    host_file = tmp_path / "host.log"
    fastmcp_file = tmp_path / "fastmcp.log"
    loggers = (
        'loggers.fastmcp.handlers = ["fastmcp_file"]\n'
        "loggers.fastmcp.propagate = false\n"
        'handlers.fastmcp_file.class = "logging.FileHandler"\n'
        f'handlers.fastmcp_file.filename = "{fastmcp_file}"\n'
    )

    with running_gate(
        tmp_path,
        stub.url,
        docs,
        web,
        extra_config=setup_toml(host_file, loggers),
    ):
        pass

    assert "Starting MCP server" in fastmcp_file.read_text()
    assert "Starting MCP server" not in host_file.read_text()
    assert "gate starting on" in host_file.read_text()


def test_a_queue_handler_in_front_of_a_handler_carries_the_lines(
    stub, docs, web, tmp_path
):
    # The form that the docs advise for a handler that sends over the network.
    lines_file = tmp_path / "host.log"
    queue = (
        'handlers.queue.class = "logging.handlers.QueueHandler"\n'
        'handlers.queue.handlers = ["file"]\n'
        "handlers.queue.respect_handler_level = true\n"
    )
    toml = setup_toml(lines_file, queue).replace(
        'root.handlers = ["file"]', 'root.handlers = ["queue"]'
    )

    with running_gate(tmp_path, stub.url, docs, web, extra_config=toml):
        pass

    assert "gate starting on" in lines_file.read_text()


@pytest.mark.parametrize(
    "table",
    [
        pytest.param(
            '[logging]\nversion = 1\nhandlers.x.class = "no_such_module.Handler"\n',
            id="class-that-does-not-exist",
        ),
        pytest.param('[logging]\nlevel = "INFO"\n', id="not-a-dictconfig"),
    ],
)
def test_a_setup_that_cannot_be_applied_stops_the_gate(tmp_path, table):
    path = write_config(tmp_path)
    path.write_text(path.read_text() + table)

    done = subprocess.run(
        [sys.executable, "-m", "reststroke.gate", str(path)],
        capture_output=True,
        check=False,
        text=True,
        timeout=60,
    )

    assert done.returncode != 0
    assert done.stderr.startswith("gate not started: logging: ")
    assert "gate starting" not in done.stderr
    output = done.stdout + done.stderr
    assert "gate-9c2e" not in output
    assert "key-7f3a" not in output
