import pytest
from gate_helpers import DOCS_KEY, WEB_KEY
from gate_servers import FakeToolServer, StubReststroke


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
