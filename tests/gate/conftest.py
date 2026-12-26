import pytest
from gate_helpers import DOCS_KEY, WEB_KEY
from gate_process import running_gate
from gate_servers import FakeToolServer, RawToolServer, ServerGroup, StubReststroke

from reststroke.gate.revisions import ACCEPTED_REVISIONS


@pytest.fixture
def stub():
    with StubReststroke() as stub:
        # An HTTP request to the gate passes the key check by default.
        stub.set_route("POST", "/agents/check/", 200, {"answer": "yes"})
        yield stub


@pytest.fixture
def tool_servers():
    """Stop the tool servers of a test together, after the fixtures that use them."""
    group = ServerGroup()
    yield group
    group.stop_all()


@pytest.fixture
def docs(tool_servers):
    return tool_servers.start(FakeToolServer("docs", DOCS_KEY))


@pytest.fixture
def web(tool_servers):
    return tool_servers.start(FakeToolServer("web", WEB_KEY))


@pytest.fixture
def gate_url(stub, docs, web, tmp_path):
    with running_gate(tmp_path, stub.url, docs, web) as url:
        yield url


@pytest.fixture(params=ACCEPTED_REVISIONS)
def link(request):
    """Run the test once for each MCP revision of the link to the tool servers."""
    return request.param


@pytest.fixture
def raw():
    with RawToolServer("docs", DOCS_KEY) as server:
        yield server
