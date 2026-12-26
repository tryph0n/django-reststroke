"""Stand-ins and a gate process for the demo tests that restart the gate.

A copy of what the demo tests use of ``tests/gate_servers.py``,
``tests/gate/gate_helpers.py``, ``tests/gate/gate_process.py`` and
``tests/polling.py``: they do not import a file of ``tests/``, because they
leave this repository with the demo. The tool server is cut down to the one
tool that these tests need: the gate only has to reach ``docs`` and ``web``.
"""

import itertools
import json
import os
import random
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import uvicorn
from demo_gate_keys import GATE_KEY, HANDLE_SECRET_FILE
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_headers
from fastmcp.server.middleware import Middleware

DOCS_KEY = "docs-key-7f3a"
WEB_KEY = "web-key-7f3a"
PENDING = {"call": "42", "answer": "pending", "deadline": "2100-01-01T00:00:00+00:00"}
TOOLS_PATH = "/reststroke/tools/"


def wait_until(condition):
    """Return the first true result of ``condition``; fail after 15 seconds."""
    deadline = time.monotonic() + 15
    while not (result := condition()):
        assert time.monotonic() < deadline, "the condition did not hold in time"
        time.sleep(0.02)
    return result


class StubReststroke:
    """A stand-in for the routes of reststroke, on 127.0.0.1 in a thread.

    ``set_route`` sets the status, the body and the delay of one route; the
    status may be a function of the decoded body of the request, and the body
    may be a tuple: each request gets the next body, and the last one repeats.
    Each request is recorded with its method, path, headers and decoded body,
    and passed to ``on_request``. A report of the served tools, sent on each tool
    list, is recorded in ``reports`` only, and it gets 200 unless a test sets
    its route.
    """

    def __init__(self):
        self.routes = {("POST", TOOLS_PATH): (200, {}, 0)}
        self.requests = []
        self.served = {}
        self.reports = []
        self.on_request = None
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def _handle(self):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length)
                request = {
                    "method": self.command,
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": json.loads(raw) if raw else None,
                }
                if self.path == TOOLS_PATH:
                    stub.reports.append(request)
                else:
                    stub.requests.append(request)
                    if stub.on_request is not None:
                        stub.on_request(self.command, self.path)
                status, body, delay = stub.routes.get(
                    (self.command, self.path), (404, b"", 0)
                )
                if callable(status):
                    status = status(request["body"])
                if isinstance(body, tuple):
                    key = (self.command, self.path)
                    served = stub.served.get(key, 0)
                    stub.served[key] = served + 1
                    body = body[min(served, len(body) - 1)]
                time.sleep(delay)
                if not isinstance(body, bytes):
                    body = json.dumps(body).encode()
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:
                    pass

            do_GET = do_POST = _handle

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}/reststroke/"
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            kwargs={"poll_interval": 0.05},
            daemon=True,
        )

    def set_route(self, method, path, status, body, delay=0):
        self.routes[(method, f"/reststroke{path}")] = (status, body, delay)
        self.served.pop((method, f"/reststroke{path}"), None)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


PORTS_PER_WORKER = 400
FIRST_WORKER_PORT = 10000
_issued = itertools.count(random.randrange(PORTS_PER_WORKER))
LAST_PORT_BELOW_SYSTEM_RANGE = 32767


def bound_socket():
    """Return a socket bound to a free port of 127.0.0.1 that nothing listens on.

    The socket stays open and holds the port: no other process can take it. A
    server that runs in this process listens on it (``Server.run(sockets=[...])``);
    a test of a server that is down keeps it open until the test ends, and a
    connection to its port is refused.
    """
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    return sock


def port_is_free(port):
    """Tell whether nothing listens on or holds ``port`` of 127.0.0.1."""
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def require_free_port(port):
    """Raise ``RuntimeError`` that names ``port`` when something holds it."""
    if not port_is_free(port):
        raise RuntimeError(f"port {port} is taken before the start of the process")


def worker_port():
    """Return a free port for a process that reads its port from its config.

    The port comes from a range of the pytest-xdist worker (``PYTEST_XDIST_WORKER``;
    worker 0 in a serial run), below the range of the ports that the system gives
    to outgoing connections. Each call takes the next port of the range, so that
    two processes of one test get two ports; a port that something holds is
    skipped, for example the port of another test session on the machine. The
    sequence starts at a random place of the range, so that two sessions on one
    machine do not walk the same ports in the same order.
    """
    worker = int(os.environ.get("PYTEST_XDIST_WORKER", "gw0").removeprefix("gw"))
    first = FIRST_WORKER_PORT + worker * PORTS_PER_WORKER
    if first + PORTS_PER_WORKER - 1 > LAST_PORT_BELOW_SYSTEM_RANGE:
        raise RuntimeError(
            f"the range of the worker gw{worker} starts at {first} and passes the "
            f"port {LAST_PORT_BELOW_SYSTEM_RANGE}, where the ports of outgoing "
            "connections begin: run fewer workers"
        )
    for _ in range(PORTS_PER_WORKER):
        port = first + next(_issued) % PORTS_PER_WORKER
        if port_is_free(port):
            return port
    raise RuntimeError(f"no free port from {first} to {first + PORTS_PER_WORKER - 1}")


class FakeToolServer:
    """A tool server over HTTP on 127.0.0.1 in a thread, with the tool ``search``.

    A call without ``Authorization: Bearer <key>`` gets a tool error.
    """

    def __init__(self, name, key):
        self.name = name
        self.key = key
        fake = self
        mcp = FastMCP(name)

        class CheckKey(Middleware):
            async def on_call_tool(self, context, call_next):
                headers = get_http_headers(include_all=True)
                if headers.get("authorization") != f"Bearer {fake.key}":
                    raise ToolError("not authorized")
                return await call_next(context)

        mcp.add_middleware(CheckKey())

        @mcp.tool
        def search(query: str) -> str:
            return f"found {query} on {name}"

        self.socket = bound_socket()
        port = self.socket.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}/mcp"
        config = uvicorn.Config(
            mcp.http_app(), host="127.0.0.1", port=port, log_level="error"
        )
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(
            target=partial(self.server.run, sockets=[self.socket]), daemon=True
        )

    def __enter__(self):
        self.thread.start()
        deadline = time.monotonic() + 15
        while not self.server.started:
            if time.monotonic() > deadline:
                raise RuntimeError("the fake tool server did not start")
            time.sleep(0.02)
        return self

    def __exit__(self, *exc):
        self.server.should_exit = True
        self.thread.join()


@contextmanager
def running_gate(
    folder, reststroke_url, docs, web, name="gate", port=None, extra_servers=None
):
    """Run the gate as a process; yield its URL; stop the process at the end.

    Without ``port``, it takes a free port of the range of the pytest-xdist worker.
    With ``port``, it raises ``RuntimeError`` that names the port when something
    holds it before the start. It also raises when the process stops at the start.

    The config and the log of the process are ``<name>.toml`` and ``<name>.log``
    in ``folder``. With ``port``, the process listens there, so that a second
    process takes the place of the first at the same URL. With ``extra_servers``
    (a dict from a name to a tool server with ``url`` and ``key``), the gate
    also serves each of them.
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
        f'handle_secret_file = "{HANDLE_SECRET_FILE}"\n'
        f"port = {port}\n"
        f'[servers.docs]\nurl = "{docs.url}"\nkey_file = "docs_key"\n'
        f'[servers.web]\nurl = "{web.url}"\nkey_file = "web_key"\n'
        f"{extra_sections}"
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
            process.terminate()
            process.wait(timeout=15)
