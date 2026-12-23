import pytest
from audit_purge_rows import world  # noqa: F401
from clocks import paris
from django.utils import timezone
from gate_keys import gate_client
from tools import superuser


@pytest.fixture
def admin_user(db):
    """The superuser of ``admin_client``, made through the shared helpers.

    It takes the place of the fixture of pytest-django, which makes the user with
    the user manager, and keeps its name, email and password.
    """
    return superuser("admin", email="admin@example.com", password="password")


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
    name (#152). Most tests are not about that list, so a user that is created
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
