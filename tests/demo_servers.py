import secrets
import threading
import time
from contextlib import contextmanager

import uvicorn
from demo_tools.server import build_server
from django.core.management import call_command
from django.db import connection
from gate_servers import closed_port


class DemoToolServer:
    """The demo tool server over HTTP on 127.0.0.1 in a thread."""

    def __init__(self, key, conninfo):
        self.key = key
        port = closed_port()
        self.url = f"http://127.0.0.1:{port}/mcp"
        config = uvicorn.Config(
            build_server(key, conninfo).http_app(),
            host="127.0.0.1",
            port=port,
            log_level="error",
        )
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self):
        self.thread.start()
        deadline = time.monotonic() + 15
        while not self.server.started:
            if time.monotonic() > deadline:
                raise RuntimeError("the demo tool server did not start")
            time.sleep(0.02)
        return self

    def __exit__(self, *exc):
        self.server.should_exit = True
        self.thread.join()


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
    conninfo = (
        f"host={settings['HOST'] or 'localhost'} port={settings['PORT'] or 5432} "
        f"dbname={settings['NAME']} user={role} password={password}"
    )
    try:
        yield role, conninfo
    finally:
        with connection.cursor() as cursor:
            quoted = connection.ops.quote_name(role)
            cursor.execute(f"DROP OWNED BY {quoted}")
            cursor.execute(f"DROP ROLE {quoted}")
