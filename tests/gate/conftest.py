import socket
import subprocess
import sys
import time

import pytest
from gate_helpers import DOCS_KEY, WEB_KEY
from gate_keys import GATE_KEY, HANDLE_SECRET_FILE
from gate_servers import FakeToolServer, StubReststroke, closed_port


@pytest.fixture
def stub():
    with StubReststroke() as stub:
        # An HTTP request to the gate passes the key check (#356) by default.
        stub.set_route("POST", "/agents/check/", 200, {"answer": "yes"})
        yield stub


@pytest.fixture
def docs():
    with FakeToolServer("docs", DOCS_KEY) as server:
        yield server


@pytest.fixture
def web():
    with FakeToolServer("web", WEB_KEY) as server:
        yield server


@pytest.fixture
def gate_url(stub, docs, web, tmp_path):
    port = closed_port()
    (tmp_path / "docs_key").write_text(DOCS_KEY + "\n")
    (tmp_path / "web_key").write_text(WEB_KEY + "\n")
    (tmp_path / "gate_key").write_text(GATE_KEY + "\n")
    (tmp_path / "gate.toml").write_text(
        f'reststroke_url = "{stub.url}"\n'
        'reststroke_key_file = "gate_key"\n'
        f'handle_secret_file = "{HANDLE_SECRET_FILE}"\n'
        f"port = {port}\n"
        f'[servers.docs]\nurl = "{docs.url}"\nkey_file = "docs_key"\n'
        f'[servers.web]\nurl = "{web.url}"\nkey_file = "web_key"\n'
    )
    with (tmp_path / "gate.log").open("w") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "reststroke.gate", str(tmp_path / "gate.toml")],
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
