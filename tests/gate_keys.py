from pathlib import Path

from django.test import Client

from reststroke.gate.config import read_key

# The key of the demo gate: the demo settings hold its hash, so each test that
# sends it also proves that the demo gate is known.
GATE_KEY = read_key(Path(__file__).resolve().parent.parent / "docker/demo/gate.key")
GATE_HEADERS = {"Authorization": f"Bearer {GATE_KEY}"}


def gate_client(**options):
    """Return a test client that sends the key of the demo gate in each request."""
    return Client(headers=GATE_HEADERS, **options)
