from pathlib import Path

from django.test import Client

from reststroke.gate.config import read_handle_secret, read_key

PROJECT = Path(__file__).resolve().parent / "testproject"
# The key of the test gate: the test settings hold its hash, so each test that
# sends it also proves that the gate is known.
GATE_KEY = read_key(PROJECT / "gate.key")
# The handle secret of the test gate: a test that builds a gate with it also
# proves that the file loads.
HANDLE_SECRET_FILE = PROJECT / "handle.secret"
HANDLE_SECRET = read_handle_secret(HANDLE_SECRET_FILE)
GATE_HEADERS = {"Authorization": f"Bearer {GATE_KEY}"}


def gate_client(**options):
    """Return a test client that sends the key of the test gate in each request."""
    return Client(headers=GATE_HEADERS, **options)
