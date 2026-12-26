import socket
import subprocess
import sys
import time
from contextlib import contextmanager

from gate_helpers import DOCS_KEY, WEB_KEY
from gate_keys import GATE_KEY, HANDLE_SECRET_FILE
from gate_servers import require_free_port, worker_port


@contextmanager
def running_gate(
    folder,
    reststroke_url,
    docs,
    web,
    secret_file=HANDLE_SECRET_FILE,
    name="gate",
    port=None,
    extra_servers=None,
    extra_config="",
    crash=False,
):
    """Run the gate as a process; yield its URL; stop the process at the end.

    Without ``port``, it takes a free port of the range of the pytest-xdist worker.
    With ``port``, it raises ``RuntimeError`` that names the port when something
    holds it before the start. It also raises when the process stops at the start.

    The config and the log of the process are ``<name>.toml`` and ``<name>.log``
    in ``folder``. Two processes of one test use two names and may share
    ``secret_file``. With ``port``, the process listens there, so that a second
    process takes the place of the first at the same URL. With ``extra_servers``
    (a dict from a name to a tool server with ``url`` and ``key``), the gate
    also serves each of them. ``extra_config`` is TOML text added at the end of
    the config file, for example a ``[logging]`` table. With ``crash``, the end
    kills the process (SIGKILL) and does not let it stop by itself, as a crash
    of the host does.
    """
    if port is None:
        port = worker_port()
    else:
        require_free_port(port)
    (folder / "docs_key").write_text(DOCS_KEY + "\n")
    (folder / "web_key").write_text(WEB_KEY + "\n")
    (folder / "gate_key").write_text(GATE_KEY + "\n")
    extra_sections = ""
    for server_name, server in (extra_servers or {}).items():
        (folder / f"{server_name}_key").write_text(server.key + "\n")
        extra_sections += (
            f'[servers.{server_name}]\nurl = "{server.url}"\n'
            f'key_file = "{server_name}_key"\n'
        )
    config = folder / f"{name}.toml"
    config.write_text(
        f'reststroke_url = "{reststroke_url}"\n'
        'reststroke_key_file = "gate_key"\n'
        f'handle_secret_file = "{secret_file}"\n'
        f"port = {port}\n"
        f'[servers.docs]\nurl = "{docs.url}"\nkey_file = "docs_key"\n'
        f'[servers.web]\nurl = "{web.url}"\nkey_file = "web_key"\n'
        f"{extra_sections}"
        f"{extra_config}"
    )
    with (folder / f"{name}.log").open("w") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "reststroke.gate", str(config)],
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 30
            while process.poll() is None and time.monotonic() < deadline:
                with socket.socket() as sock:
                    if sock.connect_ex(("127.0.0.1", port)) == 0:
                        break
                time.sleep(0.1)
            if process.poll() is not None:
                raise RuntimeError(
                    f"the gate process stopped at the start on port {port}, "
                    f"see {name}.log"
                )
            yield f"http://127.0.0.1:{port}/mcp"
        finally:
            if crash:
                process.kill()
            else:
                process.terminate()
            process.wait(timeout=15)
