import pytest
from gate_helpers import DOCS_KEY, WEB_KEY
from gate_servers import FakeToolServer, StubReststroke


@pytest.fixture
def stub():
    with StubReststroke() as stub:
        yield stub


@pytest.fixture
def docs():
    with FakeToolServer("docs", DOCS_KEY) as server:
        yield server


@pytest.fixture
def web():
    with FakeToolServer("web", WEB_KEY) as server:
        yield server
