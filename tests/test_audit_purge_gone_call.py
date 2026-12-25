from importlib import import_module

import pytest
from audit_purge_rows import NOW, old_call, pks
from django.urls import reverse
from sign_in_checks import IDP, LOCAL, MISSING, signed_in_client, the_page
from sign_in_recipe import apply_recipe
from tools import superuser

from reststroke.audit_purge import purge_audit
from reststroke.models import AuditEntry, Call
from reststroke.statuses import CallStatus


def purge_before(monkeypatch, module, now=NOW):
    """Make ``module.decide`` purge the old calls just before it runs."""
    real = module.decide

    def purge_then_decide(*args, **kwargs):
        purge_audit(0, now=now)
        return real(*args, **kwargs)

    monkeypatch.setattr(module, "decide", purge_then_decide)


@pytest.fixture(autouse=True)
def _admin_binding(request, tmp_path, monkeypatch):
    """Bind the whole admin as step 6 of the sign-in ways page does, for the cases that ask."""
    if getattr(request.node, "callspec", None) and request.node.callspec.params.get(
        "recipe", False
    ):
        with apply_recipe(tmp_path, monkeypatch):
            yield
    else:
        yield


ROUTES = pytest.mark.parametrize(
    ("route", "module"),
    [
        ("reststroke_inbox:accept", "reststroke.pages.inbox"),
        ("admin:reststroke_call_accept", "reststroke.admin.calls"),
    ],
    ids=["inbox", "admin"],
)

ROUTES_BARRED = pytest.mark.parametrize(
    ("route", "module", "recipe"),
    [
        ("reststroke_inbox:accept", "reststroke.pages.inbox", False),
        ("admin:reststroke_call_accept", "reststroke.admin.calls", False),
        ("admin:reststroke_call_accept", "reststroke.admin.calls", True),
    ],
    ids=["inbox", "admin", "admin with the recipe"],
)


def accept_a_call_that_the_run_removes(
    settings, monkeypatch, world, route, module, way
):
    """Post the acceptance of an old call that the purge removes just before decide().

    Returns:
        The client of the superuser who posts, the response, the primary key of
        the call, and the primary keys of the audit entries before the post.
    """
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    gone = old_call(world, CallStatus.REFUSED)
    client = signed_in_client(settings, superuser("root"), way)
    purge_before(monkeypatch, import_module(module))
    entries = pks(AuditEntry)
    response = client.post(
        reverse(route, args=[gone.pk]), {"fingerprint": gone.fingerprint}
    )
    return client, response, gone.pk, entries


@ROUTES
def test_a_decision_on_a_call_that_the_run_removed_gives_404(
    world, settings, monkeypatch, route, module
):
    _, response, gone, entries = accept_a_call_that_the_run_removes(
        settings, monkeypatch, world, route, module, IDP
    )

    assert response.status_code == 404
    assert not Call.objects.filter(pk=gone).exists()
    assert pks(AuditEntry) <= entries


@ROUTES_BARRED
def test_a_barred_decision_on_a_call_that_the_run_removed_gives_the_reference_403(
    world, settings, monkeypatch, route, module, recipe
):
    client, response, gone, entries = accept_a_call_that_the_run_removes(
        settings, monkeypatch, world, route, module, LOCAL
    )

    assert response.status_code == 403
    assert the_page(response) == the_page(client.get(reverse(route, args=[MISSING])))
    assert not Call.objects.filter(pk=gone).exists()
    assert pks(AuditEntry) <= entries
