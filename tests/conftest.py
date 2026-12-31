import os
import subprocess

import pytest
from audit_purge_rows import world  # noqa: F401
from clocks import paris
from django.utils import timezone
from gate_keys import gate_client
from gate_servers import bound_socket
from tools import superuser


@pytest.fixture
def admin_user(db):
    """The superuser of ``admin_client``, made through the shared helpers.

    It takes the place of the fixture of pytest-django, which makes the user with
    the user manager, and keeps its name, email and password.
    """
    return superuser("admin", email="admin@example.com", password="password")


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
def gate():
    """A client of the routes of reststroke, with the key of the test gate."""
    return gate_client(enforce_csrf_checks=True)


@pytest.fixture(autouse=True)
def _fast_password_hasher(settings):
    """Hash test passwords with MD5, not with the default slow hasher.

    The settings keep the default hasher. The change of the setting clears the
    hasher cache of Django, and the ``settings`` fixture undoes it after each test.
    """
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture(autouse=True)
def _agents_act_for_everyone():
    """List every test user in the list of every test agent, as a default.

    reststroke refuses each call whose requester the list of its agent does not
    name. Most tests are not about that list, so a user that is created
    joins the requesters of each agent, and an agent that is created lists each
    user. A test of the list sets the exact list of the agent.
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
def clock(monkeypatch):
    """Return a function that sets the reading of the clock of the project.

    The reading starts at noon on 10 June 2026 in Paris.
    """

    def set_clock(moment):
        monkeypatch.setattr(timezone, "now", lambda: moment)

    set_clock(paris(10, 12))
    return set_clock


@pytest.fixture
def git(tmp_path, monkeypatch):
    """Run git in a new repository: one commit on main, then the branch "work"."""
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Ana")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "ana@acme.example")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.chdir(tmp_path)

    def run(*args):
        done = subprocess.run(
            ["git", *args], capture_output=True, text=True, check=True
        )
        return done.stdout.strip()

    run("init", "--initial-branch=main")
    run("commit", "--allow-empty", "-m", "chore: start")
    run("switch", "--create", "work")
    return run
