import pytest
from gate_helpers import DOCS_KEY, LINKS, WEB_KEY, open_link
from gate_process import running_gate
from gate_servers import FakeToolServer, RawToolServer, StubReststroke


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
    with running_gate(tmp_path, stub.url, docs, web) as url:
        yield url


@pytest.fixture(params=LINKS)
def link(request, monkeypatch):
    """Run the test once for each revision of the link to the tool servers."""
    open_link(monkeypatch, request.param)
    return request.param


@pytest.fixture
def modern_link(monkeypatch):
    """Run the test on a 2026-07-28 link to the tool servers."""
    open_link(monkeypatch, "2026-07-28")


@pytest.fixture
def raw():
    with RawToolServer("docs", DOCS_KEY) as server:
        yield server
