import pytest
from gate_keys import gate_client
from pydantic_ai import models

# No test may reach a real AI provider: a request from a real model raises.
models.ALLOW_MODEL_REQUESTS = False


@pytest.fixture
def gate():
    """A client of the routes of reststroke, with the key of the demo gate."""
    return gate_client(enforce_csrf_checks=True)
