import socket
import subprocess
import sys
import time
from contextlib import contextmanager

from gate_helpers import DOCS_KEY, WEB_KEY
from gate_keys import GATE_KEY, HANDLE_SECRET_FILE
from gate_servers import closed_port


@contextmanager
def running_gate(
    folder,
    reststroke_url,
    docs,
    web,
    secret_file=HANDLE_SECRET_FILE,
    name="gate",
    port=None,
    billing=None,
):
    """Run the gate as a process; yield its URL; stop the process at the end.

    The config and the log of the process are ``<name>.toml`` and ``<name>.log``
    in ``folder``. Two processes of one test use two names and may share
    ``secret_file``. With ``port``, the process listens there, so that a second
    process takes the place of the first at the same URL. With ``billing`` (a
    tool server with ``url`` and ``key``), the gate also serves it.
    """
    port = port or closed_port()
    (folder / "docs_key").write_text(DOCS_KEY + "\n")
    (folder / "web_key").write_text(WEB_KEY + "\n")
    (folder / "gate_key").write_text(GATE_KEY + "\n")
    billing_section = ""
    if billing is not None:
        (folder / "billing_key").write_text(billing.key + "\n")
        billing_section = (
            f'[servers.billing]\nurl = "{billing.url}"\nkey_file = "billing_key"\n'
        )
    config = folder / f"{name}.toml"
    config.write_text(
        f'reststroke_url = "{reststroke_url}"\n'
        'reststroke_key_file = "gate_key"\n'
        f'handle_secret_file = "{secret_file}"\n'
        f"port = {port}\n"
        f'[servers.docs]\nurl = "{docs.url}"\nkey_file = "docs_key"\n'
        f'[servers.web]\nurl = "{web.url}"\nkey_file = "web_key"\n'
        f"{billing_section}"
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
            yield f"http://127.0.0.1:{port}/mcp"
        finally:
            process.terminate()
            process.wait(timeout=15)
