"""The fixtures of the demo tests.

They stand alone: no file of ``tests/`` is loaded. The gate client sends the key
of the demo gate, and the tool servers and the stub of reststroke come from
``demo_gate_process``.

The autouse fixture ``_agents_act_for_everyone`` of ``tests/conftest.py`` is
copied: the demo tests that make an agent or a requester by hand rely on it.
The autouse fixture ``_fast_password_hasher`` of ``tests/conftest.py`` is
copied too, with one change: the fast hasher goes first and the hashers of the
demo settings stay after it, so a hash made with a default hasher of the demo
settings still verifies. The fixtures ``admin_user`` and ``world`` are left
out: the demo tests use the default ``admin_user`` of pytest-django, and none
uses ``world``.
"""

import os

# The tests read French texts, whatever the DEMO_LANGUAGE of the developer's env file.
os.environ["DEMO_LANGUAGE"] = "fr"

import pytest
from demo_gate_keys import gate_client
from demo_gate_process import (
    DOCS_KEY,
    WEB_KEY,
    FakeToolServer,
    StubReststroke,
    bound_socket,
    running_gate,
)


@pytest.fixture
def gate():
    """A client of the routes of reststroke, with the key of the demo gate."""
    return gate_client(enforce_csrf_checks=True)


@pytest.fixture
def closed_port():
    """Give a function that returns a local port that nothing listens on.

    A socket of the test holds each port, bound and not listening, until the
    test ends: no other process can take it, and a connection is refused.
    """
    held = []

    def take():
        held.append(bound_socket())
        return held[-1].getsockname()[1]

    yield take
    for sock in held:
        sock.close()


@pytest.fixture
def stub():
    with StubReststroke() as stub:
        # An HTTP request to the gate passes the key check by default.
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


@pytest.fixture(autouse=True)
def _fast_password_hasher(settings):
    """Hash test passwords with MD5 first, not with the slow default hasher.

    The hashers of the demo settings stay after it, so a hash that one of them
    made still verifies. The ``settings`` fixture undoes the change after each
    test.
    """
    settings.PASSWORD_HASHERS = [
        "django.contrib.auth.hashers.MD5PasswordHasher",
        *settings.PASSWORD_HASHERS,
    ]


@pytest.fixture(autouse=True)
def _agents_act_for_everyone():
    """List every test user in the list of every test agent, as a default.

    reststroke refuses each call whose requester the list of its agent does not
    name. Most demo tests are not about that list, so a user that is
    created joins the requesters of each agent, and an agent that is created
    lists each user. A test of the list sets the exact list of the agent.
    """
    from django.contrib.auth import get_user_model
    from django.db.models.signals import post_save

    from reststroke.models import Agent

    user_model = get_user_model()

    def list_each(sender, instance, created, raw, **kwargs):
        if not created or raw:
            return
        if sender is Agent:
            instance.requesters.add(*user_model.objects.all())
        else:
            for agent in Agent.objects.all():
                agent.requesters.add(instance)

    post_save.connect(list_each, sender=user_model, dispatch_uid="list-user")
    post_save.connect(list_each, sender=Agent, dispatch_uid="list-agent")
    yield
    post_save.disconnect(sender=user_model, dispatch_uid="list-user")
    post_save.disconnect(sender=Agent, dispatch_uid="list-agent")


@pytest.fixture
def english_demo(settings, monkeypatch):
    """Start the demo in English for one test.

    The settings are read once at the start, and ``demo_language.gettext`` reads
    the environment at each call, so a test changes both.
    """
    monkeypatch.setenv("DEMO_LANGUAGE", "en")
    settings.DEMO_LANGUAGE = settings.LANGUAGE_CODE = "en"
    settings.LANGUAGE_COOKIE_NAME = "django_language_en"


@pytest.fixture(params=["fr", "en"])
def each_language(request):
    """Run a test once in French and once in English, and give the language."""
    if request.param == "en":
        request.getfixturevalue("english_demo")
    return request.param
