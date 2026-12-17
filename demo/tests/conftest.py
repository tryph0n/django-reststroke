"""The fixtures of the demo tests.

The demo tests use the fixtures of ``tests/conftest.py`` and of
``tests/gate/conftest.py``: the gate client, the stub of reststroke and the tool
servers of the gate. Another run of pytest does not read these files, so this
file registers them as plugins instead of copying them.
"""

import importlib.util
from pathlib import Path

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
