import asyncio
import secrets
import threading
import time
from contextlib import contextmanager
from functools import partial

import uvicorn
from demo_gate_keys import GATE_KEY, HANDLE_SECRET
from demo_gate_process import bound_socket
from demo_tools.server import build_server
from django.core.management import call_command
from django.db import connection
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from psycopg.conninfo import make_conninfo

from reststroke.gate.agent_key import http_middleware
from reststroke.gate.config import GateConfig, ToolServer
from reststroke.gate.server import build_gate

KEY = "demo-key-7f3a"
REQUESTER_KEY = "io.github.tryph0n.reststroke/requester"


def call(server, tool, arguments, key=KEY, meta=None):
    headers = {"Authorization": f"Bearer {key}"} if key else {}

    async def run():
        transport = StreamableHttpTransport(server.url, headers=headers)
        async with Client(transport) as client:
            return await client.call_tool(
                tool, arguments, raise_on_error=False, meta=meta
            )

    return asyncio.run(run())


def text(result):
    return "".join(block.text for block in result.content)


def names_for(server, requester):
    meta = None if requester is None else {REQUESTER_KEY: requester}
    result = call(server, "list_customer_names", {}, meta=meta)
    assert not result.is_error
    return result.data


def late_invoices_for(server, requester):
    meta = None if requester is None else {REQUESTER_KEY: requester}
    result = call(server, "list_late_invoices", {}, meta=meta)
    assert not result.is_error
    return result.structured_content["result"]


class HttpServer:
    """An ASGI app over HTTP on 127.0.0.1 in a thread; its MCP URL is ``url``."""

    def __init__(self, app):
        self.socket = bound_socket()
        port = self.socket.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}/mcp"
        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(
            target=partial(self.server.run, sockets=[self.socket]), daemon=True
        )

    def __enter__(self):
        self.thread.start()
        deadline = time.monotonic() + 15
        while not self.server.started:
            if time.monotonic() > deadline:
                raise RuntimeError("the server did not start")
            time.sleep(0.02)
        return self

    def __exit__(self, *exc):
        self.server.should_exit = True
        self.thread.join()


class DemoToolServer(HttpServer):
    """The demo tool server over HTTP on 127.0.0.1 in a thread."""

    def __init__(self, key, conninfo):
        super().__init__(build_server(key, conninfo).http_app())
        self.key = key


@contextmanager
def tools_account(monkeypatch):
    """Make a database account for the tools; yield ``(role, conninfo)``.

    The account is dropped on exit. ``monkeypatch`` sets the password variable.
    """
    role = f"demo_tools_test_{secrets.token_hex(4)}"
    password = f"test-{secrets.token_hex(8)}"
    monkeypatch.setenv("DEMO_TOOLS_DB_PASSWORD", password)
    call_command("demo_tools_account", role=role)
    settings = connection.settings_dict
    conninfo = make_conninfo(
        host=settings["HOST"] or "localhost",
        port=settings["PORT"] or None,
        dbname=settings["NAME"],
        user=role,
        password=password,
    )
    try:
        yield role, conninfo
    finally:
        with connection.cursor() as cursor:
            quoted = connection.ops.quote_name(role)
            cursor.execute(f"DROP OWNED BY {quoted}")
            cursor.execute(f"DROP ROLE {quoted}")


@contextmanager
def running_tools(monkeypatch):
    """Run the demo tool server on its own database account and yield it."""
    with tools_account(monkeypatch) as (_, conninfo):
        server = DemoToolServer(KEY, conninfo)
        server.conninfo = conninfo
        with server:
            yield server


def demo_gate(reststroke_url, tools):
    """Build a gate that reaches the demo tool server ``tools``."""
    return build_gate(demo_gate_config(reststroke_url, tools))


def http_demo_gate(reststroke_url, tools):
    """Return a gate over HTTP in key mode, as ``python -m reststroke.gate`` runs it.

    Unlike ``demo_gate``, it checks the key of the agent in the header on each
    request, so the gate refuses the request of a stopped agent with HTTP 403.
    """
    config = demo_gate_config(reststroke_url, tools)
    return HttpServer(build_gate(config).http_app(middleware=http_middleware(config)))


def demo_gate_config(reststroke_url, tools):
    return GateConfig(
        reststroke_url=reststroke_url,
        reststroke_key=GATE_KEY,
        handle_secret=HANDLE_SECRET,
        time_limit=5.0,
        servers=(ToolServer("billing", tools.url, KEY),),
    )
