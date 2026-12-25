from contextlib import contextmanager
from functools import partial

from gate_helpers import DOCS_KEY, PENDING, WEB_KEY
from gate_process import running_gate
from gate_servers import FakeToolServer, StubReststroke


@contextmanager
def waiting_gate(tmp_path):
    """Give a stand-in for reststroke where the call of an agent waits for a person.

    Yields:
        The stand-in, and a function that runs a gate as a process between it and
        two tool servers, as the context manager of ``running_gate``.
    """
    with (
        StubReststroke() as stub,
        FakeToolServer("docs", DOCS_KEY) as docs,
        FakeToolServer("web", WEB_KEY) as web,
    ):
        stub.set_route("POST", "/agents/check/", 200, {"answer": "yes"})
        stub.set_route("POST", "/calls/", 201, PENDING)
        stub.set_route("GET", "/calls/42/", 200, PENDING)
        yield stub, partial(running_gate, tmp_path, stub.url, docs, web)
