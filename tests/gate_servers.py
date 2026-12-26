import asyncio
import itertools
import json
import os
import random
import socket
import threading
import time
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import uvicorn
from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_headers
from fastmcp.server.middleware import Middleware
from mcp.shared.inbound import encode_header_value
from mcp.types import (
    ElicitRequest,
    ElicitRequestFormParams,
    InputRequiredResult,
    LoggingMessageNotification,
    LoggingMessageNotificationParams,
    SamplingMessage,
    TextContent,
)

from reststroke.gate.revisions import (
    ACCEPTED_REVISIONS,
    MODERN_REVISION,
    SESSION_REVISION,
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
    """A tool server over HTTP on 127.0.0.1 in a thread.

    Its tools are ``search``, ``slow`` (it answers after 3 seconds), ``fail``
    (a tool error), ``ask_input`` and
    ``ask_state`` (an ``input_required`` result, with input requests or with
    only a request state), ``read_input`` (it gives back the input responses
    that it got), and ``ask_client`` (it sends sampling, elicitation
    and roots requests to the client and gives back an outcome for each), and
    ``log_message`` (it sends a log message to the client, then answers), and
    ``progress`` (it reports progress, then answers).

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
        async def progress(ctx: Context) -> str:
            await ctx.report_progress(1, 2, "progress-text-7f3a")
            return "progressed"

        @mcp.tool
        async def ask_client(ctx: Context) -> str:
            return json.dumps(await ask_the_client(ctx))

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

    def request_stop(self):
        """Ask the server to stop, without waiting for it."""
        self.server.should_exit = True

    def stop(self):
        self.request_stop()
        self.thread.join()

    def __exit__(self, *exc):
        self.stop()


class ServerGroup:
    """Tool servers of one test that stop together.

    uvicorn takes about 0.2 s to see a stop request, so servers that stop one
    after the other cost that time each; here every stop is requested first,
    then every thread is joined.
    """

    def __init__(self):
        self.servers = []

    def start(self, server):
        self.servers.append(server)
        return server.__enter__()

    def stop_all(self):
        for server in self.servers:
            server.request_stop()
        for server in self.servers:
            server.stop()


EMPTY_SCHEMA = {"type": "object", "properties": {}}
MARKED_SCHEMA = {
    "type": "object",
    "properties": {"region": {"type": "string", "x-mcp-header": "Region"}},
}
REF_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "properties": {
        "item": {"$ref": "#/$defs/item"},
        "remote": {"$ref": "https://example.com/schemas/remote.json"},
    },
    "$defs": {
        "item": {"type": "object", "properties": {"id": {"type": "integer"}}},
        "unused": {"type": "string"},
    },
}
ANY_SCHEMA = {
    "anyOf": [
        {"type": "object", "properties": {"n": {"type": "string"}}},
        {"type": "array"},
    ]
}
RICH_CONTENT = [
    {"type": "text", "text": "first-7f3a"},
    {"type": "text", "text": "second-7f3a"},
    {"type": "image", "data": "aGk=", "mimeType": "image/png"},
    {"type": "audio", "data": "aGk=", "mimeType": "audio/wav"},
    {
        "type": "resource",
        "resource": {"uri": "file:///r.txt", "mimeType": "text/plain", "text": "r"},
    },
]
RESULT_META = {
    "com.example/trace": "trace-7f3a",
    "io.modelcontextprotocol/serverInfo": {"name": "the-tool-server", "version": "9"},
}
SECOND_PAGE = "page-2"
LOG_TEXT = "log-text-7f3a"
STRUCTURED_SCHEMA = {
    "type": "object",
    "properties": {"n": {"type": "integer"}},
    "required": ["n"],
}


class RawToolServer:
    """A tool server over HTTP with no MCP library: it gives the answer that a test names.

    It speaks 2025-11-25 and 2026-07-28, as a tool server that offers both. Its
    tools, which all take any arguments: ``search``, ``made_up`` (a result with
    a made-up ``resultType``), ``no_type`` (a result with no ``resultType``,
    also on a 2026-07-28 link), ``drop`` (it closes the connection with no
    answer), ``sse_drop`` (a stream with one empty event, then the connection
    closes), ``structured`` (a result that breaks its output schema),
    ``redirect`` (a 307 to ``/moved``, which is a 307 to itself), ``notify``
    (a stream with a ``tools/list_changed`` notice, then the result), ``log``
    (a stream with a log message, then the result) and ``marked`` (on the
    second page of the list; its argument ``region`` has the mark
    ``x-mcp-header``, and on a 2026-07-28 link a call without the matching
    ``Mcp-Param-Region`` header is refused), ``refs`` (input and output schemas
    with a local ``$ref``, a ``$ref`` to a URL and an unused ``$defs``),
    ``rich_error`` (a tool error with two texts, an image, an audio, a resource,
    a structured content and a ``_meta``), ``empty_error`` (a tool error with no
    content), ``with_meta`` (a result with a structured content and a ``_meta``
    that names the tool server), ``list_result`` (a result whose structured
    content is a list), ``null_result`` (a result whose structured content is
    null) and ``any_shape`` (an output schema that is not an object, and a
    result that is one). Three tools take ``taking`` seconds: ``mute`` (no byte
    until its result), ``quiet`` (the headers of a stream and one ping, then no
    byte until its result) and ``lines`` (a ping each ``ping_every`` seconds,
    then its result). ``acts_as`` maps a tool name to the tool that it
    imitates, so a test can make the come-back tool slow.

    ``speaks`` lists the revisions that the server answers; a request of another
    revision gets HTTP 400 with an empty body, or, with ``names_other``, the error
    -32022 that names the revisions of the server. ``asked`` holds the revision of
    each request, in order: ``server/discover`` and a header of 2026-07-28 are a
    request of 2026-07-28, any other is one of 2025-11-25.

    ``hidden`` holds the names of the tools that the list leaves out,
    ``list_delay`` (seconds) delays the list, and ``list_status``, when not 200,
    is the HTTP status of the list.

    ``agrees`` is the ``protocolVersion`` of its ``initialize`` answer
    (2025-11-25 by default); a test may change it while the server runs.

    ``calls`` holds each ``tools/call``: the tool name, its arguments, the keys
    of its ``_meta`` with their values, the request headers and the whole
    ``params``. ``methods`` holds the method of each request, in order.
    """

    def __init__(
        self,
        name,
        key,
        speaks=ACCEPTED_REVISIONS,
        names_other=False,
        agrees=SESSION_REVISION,
    ):
        self.name = name
        self.key = key
        self.speaks = speaks
        self.names_other = names_other
        self.agrees = agrees
        self.calls = []
        self.methods = []
        self.asked = []
        self.hidden = set()
        self.list_delay = 0
        self.list_status = 200
        self.taking = 1.0
        self.ping_every = 0.1
        self.acts_as = {}
        raw = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def reply(self, body, status=200):
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def result(self, message, result):
                self.reply({"jsonrpc": "2.0", "id": message["id"], "result": result})

            def refuse_revision(self, message):
                if not raw.names_other:
                    self.send_response(400)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                error = {
                    "code": -32022,
                    "message": "Unsupported protocol version",
                    "data": {"supported": list(raw.speaks)},
                }
                self.reply({"jsonrpc": "2.0", "id": message["id"], "error": error}, 400)

            def do_GET(self):
                raw.methods.append("HTTP GET")
                self.reply({}, 405)

            def do_DELETE(self):
                self.reply({}, 200)

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                message = json.loads(self.rfile.read(length))
                headers = {k.lower(): v for k, v in self.headers.items()}
                method = message["method"]
                raw.methods.append(method)
                if "id" not in message:
                    self.send_response(202)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                modern = headers.get("mcp-protocol-version") == MODERN_REVISION
                asked = (
                    MODERN_REVISION
                    if modern or method == "server/discover"
                    else SESSION_REVISION
                )
                raw.asked.append(asked)
                if asked not in raw.speaks:
                    self.refuse_revision(message)
                    return
                final = {"resultType": "complete"} if modern else {}
                if method == "initialize":
                    self.result(
                        message,
                        {
                            "protocolVersion": raw.agrees,
                            "capabilities": {"tools": {}},
                            "serverInfo": {"name": raw.name, "version": "1"},
                        },
                    )
                elif method == "server/discover":
                    self.result(
                        message,
                        {
                            "supportedVersions": ["2025-11-25", MODERN_REVISION],
                            "capabilities": {"tools": {}},
                            "ttlMs": 0,
                            "cacheScope": "private",
                            **final,
                        },
                    )
                elif method == "tools/list":
                    time.sleep(raw.list_delay)
                    if raw.list_status != 200:
                        self.reply({}, raw.list_status)
                        return
                    self.list_page(message, modern, final)
                elif method == "tools/call":
                    self.call(message, final, headers)
                else:
                    self.result(message, final)

            def list_page(self, message, modern, final):
                page = {"ttlMs": 0, "cacheScope": "private"} if modern else {}
                if (message.get("params") or {}).get("cursor") == SECOND_PAGE:
                    tools = [{"name": "marked", "inputSchema": MARKED_SCHEMA}]
                else:
                    tools = [
                        {"name": tool, "inputSchema": EMPTY_SCHEMA}
                        for tool in RAW_TOOLS
                    ]
                    page["nextCursor"] = SECOND_PAGE
                for tool in tools:
                    if tool["name"] == "structured":
                        tool["outputSchema"] = STRUCTURED_SCHEMA
                    if tool["name"] == "any_shape":
                        tool["outputSchema"] = ANY_SCHEMA
                    if tool["name"] == "refs":
                        tool["inputSchema"] = REF_SCHEMA
                        tool["outputSchema"] = REF_SCHEMA
                # A 2025-11-25 client refuses a list with an output schema that is
                # not an object, so only a 2026-07-28 link lists such a tool.
                if not modern:
                    tools = [tool for tool in tools if tool["name"] != "any_shape"]
                tools = [tool for tool in tools if tool["name"] not in raw.hidden]
                self.result(message, {"tools": tools, **page, **final})

            def slow(self, message, name, result):
                """Answer after ``taking`` seconds, with the bytes of ``name``."""
                answer = {"jsonrpc": "2.0", "id": message["id"], "result": result}
                try:
                    if name == "mute":
                        time.sleep(raw.taking)
                        self.reply(answer)
                        return
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    if name == "quiet":
                        time.sleep(raw.taking)
                    else:
                        for _ in range(round(raw.taking / raw.ping_every)):
                            time.sleep(raw.ping_every)
                            self.wfile.write(b": ping\n\n")
                            self.wfile.flush()
                    self.wfile.write(f"data: {json.dumps(answer)}\n\n".encode())
                    self.wfile.flush()
                except OSError:
                    pass
                self.close_connection = True

            def call(self, message, final, headers):
                params = message["params"]
                raw.calls.append(
                    {
                        "tool": params["name"],
                        "arguments": params.get("arguments"),
                        "meta": dict(params.get("_meta") or {}),
                        "headers": headers,
                        "params": params,
                    }
                )
                name = params["name"]
                text = {"content": [{"type": "text", "text": f"ran {name}"}]}
                name = raw.acts_as.get(name, name)
                if (
                    name == "marked"
                    and final
                    and headers.get("mcp-param-region")
                    != encode_header_value(params["arguments"]["region"])
                ):
                    self.reply(
                        {
                            "jsonrpc": "2.0",
                            "id": message["id"],
                            "error": {"code": -32001, "message": "header mismatch"},
                        },
                        400,
                    )
                elif name == "made_up":
                    self.result(message, {**text, "resultType": "made-up-7f3a"})
                elif name == "no_type":
                    self.result(message, text)
                elif name in ("mute", "quiet", "lines"):
                    self.slow(message, name, {**text, **final})
                elif name == "drop":
                    self.close_connection = True
                    self.connection.close()
                elif name == "sse_drop":
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.wfile.write(b"id: ev-1\nretry: 10\ndata: \n\n")
                    self.wfile.flush()
                    self.close_connection = True
                elif name == "redirect":
                    self.send_response(307)
                    self.send_header("Location", "/moved")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                elif name in ("notify", "log"):
                    notice = (
                        {"jsonrpc": "2.0", "method": "notifications/tools/list_changed"}
                        if name == "notify"
                        else {
                            "jsonrpc": "2.0",
                            "method": "notifications/message",
                            "params": {"level": "warning", "data": LOG_TEXT},
                        }
                    )
                    answer = {
                        "jsonrpc": "2.0",
                        "id": message["id"],
                        "result": {**text, **final},
                    }
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    for event in (notice, answer):
                        self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())
                    self.wfile.flush()
                    self.close_connection = True
                elif name == "rich_error":
                    self.result(
                        message,
                        {
                            "content": RICH_CONTENT,
                            "structuredContent": {"n": 1},
                            "isError": True,
                            "_meta": RESULT_META,
                            **final,
                        },
                    )
                elif name == "empty_error":
                    self.result(message, {"content": [], "isError": True, **final})
                elif name == "with_meta":
                    self.result(
                        message,
                        {**text, "structuredContent": {"n": 1}, "_meta": RESULT_META}
                        | final,
                    )
                elif name == "any_shape":
                    self.result(
                        message, {**text, "structuredContent": {"n": "x"}, **final}
                    )
                elif name == "null_result":
                    self.result(message, {**text, "structuredContent": None, **final})
                elif name == "list_result":
                    self.result(
                        message, {**text, "structuredContent": [1, "a"], **final}
                    )
                elif name == "structured":
                    self.result(
                        message, {**text, "structuredContent": {"n": "x"}, **final}
                    )
                else:
                    self.result(message, {**text, **final})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}/mcp"
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            kwargs={"poll_interval": 0.05},
            daemon=True,
        )

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


RAW_TOOLS = (
    "search",
    "made_up",
    "no_type",
    "drop",
    "sse_drop",
    "structured",
    "refs",
    "rich_error",
    "empty_error",
    "with_meta",
    "list_result",
    "null_result",
    "any_shape",
    "redirect",
    "notify",
    "log",
)
