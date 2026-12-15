from pathlib import Path

from django.test import Client

from reststroke.gate.config import read_handle_secret, read_key

# The key of the demo gate: the demo settings hold its hash, so each test that
# sends it also proves that the demo gate is known.
GATE_KEY = read_key(Path(__file__).resolve().parent.parent / "docker/demo/gate.key")
# The handle secret of the demo gate: a test that builds a gate with it also
# proves that the file of the demo loads.
HANDLE_SECRET_FILE = (
    Path(__file__).resolve().parent.parent / "docker/demo/handle.secret"
)
HANDLE_SECRET = read_handle_secret(HANDLE_SECRET_FILE)
GATE_HEADERS = {"Authorization": f"Bearer {GATE_KEY}"}


def gate_client(**options):
    """Return a test client that sends the key of the demo gate in each request."""
    return Client(headers=GATE_HEADERS, **options)
