import asyncio
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import uvicorn
from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_headers
from fastmcp.server.middleware import Middleware
from mcp.types import (
    ElicitRequest,
    ElicitRequestFormParams,
    InputRequiredResult,
    LoggingMessageNotification,
    LoggingMessageNotificationParams,
    SamplingMessage,
    TextContent,
)


async def ask_the_client(ctx):
    """Send sampling, elicitation and roots requests; return each outcome.

    The outcome is ``"answered"`` when the client answered, else ``"error"``.
    """
    asks = {
        "sampling": lambda: ctx.session.create_message(
            messages=[
                SamplingMessage(
                    role="user", content=TextContent(type="text", text="hello")
                )
            ],
            max_tokens=5,
        ),
        "elicitation": lambda: ctx.session.elicit_form(
            "question-7f3a",
            {"type": "object", "properties": {"x": {"type": "string"}}},
        ),
        "roots": lambda: ctx.session.list_roots(),
    }
    outcomes = {}
    for feature, ask in asks.items():
        try:
            await ask()
        # Any failure of the request counts as an error, whatever its cause.
        except Exception:  # noqa: BLE001
            outcomes[feature] = "error"
        else:
            outcomes[feature] = "answered"
    return outcomes


TOOLS_PATH = "/reststroke/tools/"
SLOW_TOOL_SECONDS = 3


class StubReststroke:
    """A stand-in for the routes of reststroke, on 127.0.0.1 in a thread.

    ``set_route`` sets the status, the body and the delay of one route; the
    status may be a function of the decoded body of the request, and the body
    may be a tuple: each request gets the next body, and the last one repeats.
    Each request is recorded with its method, path, headers and decoded body,
    and passed to ``on_request``. A report of the served tools (#187), sent on each tool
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


def closed_port():
    """Return a local port that nothing listens on."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class FakeToolServer:
    """A tool server over HTTP on 127.0.0.1 in a thread.

    Its tools are ``search``, ``slow`` (it answers after 3 seconds), ``fail``
    (a tool error), ``ask_input`` and
    ``ask_state`` (an ``input_required`` result, with input requests or with
    only a request state), ``read_input`` (it gives back the input responses
    that it got), and ``ask_client`` (it sends sampling, elicitation
    and roots requests to the client and gives back an outcome for each), and
    ``log_message`` (it sends a log message to the client, then answers).

    ``setup``, if given, is called with the FastMCP server before the tools are
    added, to give the server more than tools (resources, prompts).

    A middleware records in ``methods`` the method of each request and
    notification that reaches the server, in order. Another middleware records
    in ``calls`` each call that reaches the tool: the tool name, the raw
    arguments, the keys of the request ``_meta`` and the request headers. Each
    request that has a session records its MCP revision in ``versions``. When
    ``probe_on_list`` is true, the tool list also sends the three requests and
    records their outcomes in ``list_probes``. ``list_delay`` and
    ``initialize_delay`` (seconds) delay the answer of the tool list and of the
    handshake. A call without ``Authorization: Bearer <key>`` gets a tool error
    and is not recorded as a call to the tool.
    """

    def __init__(self, name, key, setup=None):
        self.name = name
        self.key = key
        self.calls = []
        self.methods = []
        self.versions = []
        self.probe_on_list = False
        self.list_delay = 0
        self.initialize_delay = 0
        self.list_probes = []
        fake = self
        mcp = FastMCP(name)
        if setup is not None:
            setup(mcp)

        class RecordMethods(Middleware):
            async def on_message(self, context, call_next):
                fake.methods.append(context.method)
                request_context = context.fastmcp_context.request_context
                if request_context is not None:
                    fake.versions.append(request_context.protocol_version)
                return await call_next(context)

        mcp.add_middleware(RecordMethods())

        class Record(Middleware):
            async def on_call_tool(self, context, call_next):
                headers = get_http_headers(include_all=True)
                if headers.get("authorization") != f"Bearer {fake.key}":
                    raise ToolError("not authorized")
                meta = context.fastmcp_context.request_context.meta
                fake.calls.append(
                    {
                        "tool": context.message.name,
                        "arguments": context.message.arguments,
                        "meta": dict(meta or {}),
                        "headers": headers,
                    }
                )
                return await call_next(context)

        mcp.add_middleware(Record())

        class DelayInitialize(Middleware):
            async def on_initialize(self, context, call_next):
                await asyncio.sleep(fake.initialize_delay)
                return await call_next(context)

        mcp.add_middleware(DelayInitialize())

        class ProbeList(Middleware):
            async def on_list_tools(self, context, call_next):
                await asyncio.sleep(fake.list_delay)
                if fake.probe_on_list:
                    outcomes = await ask_the_client(context.fastmcp_context)
                    fake.list_probes.append(outcomes)
                return await call_next(context)

        mcp.add_middleware(ProbeList())

        @mcp.tool
        def search(
            query: str,
            limit: int = 1,
            ratio: float = 0.0,
            filters: dict | None = None,
            tags: list[str] | None = None,
        ) -> str:
            return f"found {query} on {name}"

        @mcp.tool
        async def slow() -> str:
            await asyncio.sleep(SLOW_TOOL_SECONDS)
            return f"slow on {name}"

        @mcp.tool
        def fail() -> str:
            raise ToolError("tool-error-7f3a")

        @mcp.tool
        def ask_input(ctx: Context) -> str | InputRequiredResult:
            params = ElicitRequestFormParams(
                message="question-7f3a",
                requested_schema={
                    "type": "object",
                    "properties": {"answer": {"type": "string"}},
                    "required": ["answer"],
                },
            )
            return InputRequiredResult(
                result_type="input_required",
                input_requests={
                    "answer": ElicitRequest(method="elicitation/create", params=params)
                },
            )

        @mcp.tool
        def ask_state(ctx: Context) -> str | InputRequiredResult:
            return InputRequiredResult(
                result_type="input_required", request_state="state-7f3a"
            )

        @mcp.tool
        def read_input(ctx: Context) -> str:
            return json.dumps(ctx.input_responses)

        @mcp.tool
        async def log_message(ctx: Context) -> str:
            await ctx.session.send_notification(
                LoggingMessageNotification(
                    params=LoggingMessageNotificationParams(
                        level="info", data="log-text-7f3a"
                    )
                ),
                related_request_id=ctx.request_id,
            )
            return "logged"

        @mcp.tool
        async def ask_client(ctx: Context) -> str:
            return json.dumps(await ask_the_client(ctx))

        port = closed_port()
        self.url = f"http://127.0.0.1:{port}/mcp"
        config = uvicorn.Config(
            mcp.http_app(), host="127.0.0.1", port=port, log_level="error"
        )
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self):
        self.thread.start()
        deadline = time.monotonic() + 15
        while not self.server.started:
            if time.monotonic() > deadline:
                raise RuntimeError("the fake tool server did not start")
            time.sleep(0.02)
        return self

    def stop(self):
        self.server.should_exit = True
        self.thread.join()

    def __exit__(self, *exc):
        self.stop()
