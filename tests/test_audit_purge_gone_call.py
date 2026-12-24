from importlib import import_module

import pytest
from audit_purge_rows import NOW, old_call, pks
from django.urls import reverse
from sign_in_checks import IDP, LOCAL, MISSING, signed_in_client, the_page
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


@pytest.mark.parametrize(
    ("route", "module"),
    [
        ("reststroke_inbox:accept", "reststroke.pages.inbox"),
        ("admin:reststroke_call_accept", "reststroke.admin.calls"),
    ],
    ids=["inbox", "admin"],
)
@pytest.mark.parametrize(
    ("way", "status"),
    [(IDP, 404), (LOCAL, 403)],
    ids=["allowed-way", "barred-way"],
)
def test_a_decision_on_a_call_that_the_run_removed_gives_404_or_the_reference_403(
    world, settings, monkeypatch, route, module, way, status
):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    gone = old_call(world, CallStatus.REFUSED)
    client = signed_in_client(settings, superuser("root"), way)
    reference = the_page(client.get(reverse(route, args=[MISSING])))
    purge_before(monkeypatch, import_module(module))
    entries = pks(AuditEntry)

    response = client.post(
        reverse(route, args=[gone.pk]), {"fingerprint": gone.fingerprint}
    )

    assert response.status_code == status
    if status == 403:
        assert the_page(response) == reference
    assert not Call.objects.filter(pk=gone.pk).exists()
    assert pks(AuditEntry) <= entries
