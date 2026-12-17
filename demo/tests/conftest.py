"""The fixtures of the demo tests.

The demo tests use the fixtures of ``tests/conftest.py`` and of
``tests/gate/conftest.py``: the stub of reststroke, the tool servers of the gate
and the fixtures that apply to each test. The gate client is the exception: the
fixture ``gate`` below sends the key of the demo gate. Another run of pytest does
not read these files, so this file registers them as plugins instead of copying
them.
"""

import importlib.util
from pathlib import Path

import pytest
from demo_gate_keys import gate_client

TESTS = Path(__file__).resolve().parents[2] / "tests"
SHARED = {
    "tests_conftest": TESTS / "conftest.py",
    "gate_conftest": TESTS / "gate" / "conftest.py",
}


def pytest_configure(config):
    for name, path in SHARED.items():
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        config.pluginmanager.register(module, name)


@pytest.fixture
def gate():
    """A client of the routes of reststroke, with the key of the demo gate.

    It takes the place of the fixture of ``tests/conftest.py``, which sends the
    key of the test gate.
    """
    return gate_client(enforce_csrf_checks=True)
