from audit_purge_rows import NOW, pks
from django.urls import reverse
from inbox_helpers import url
from test_audit_purge_calls import old_call
from tools import client_of, person, superuser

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


def test_the_inbox_answers_not_found_to_a_decision_on_a_call_that_the_run_removed(
    world, monkeypatch
):
    from reststroke.pages import inbox

    gone = old_call(world, CallStatus.REFUSED)
    decider = person("decider", world["tool"])
    purge_before(monkeypatch, inbox)
    entries = pks(AuditEntry)
    response = client_of(decider).post(
        url("accept", gone), {"fingerprint": gone.fingerprint}
    )
    assert response.status_code == 404
    assert not Call.objects.filter(pk=gone.pk).exists()
    assert pks(AuditEntry) <= entries


def test_the_admin_answers_not_found_to_a_decision_on_a_call_that_the_run_removed(
    world, monkeypatch
):
    from reststroke.admin import calls

    gone = old_call(world, CallStatus.REFUSED)
    purge_before(monkeypatch, calls)
    response = client_of(superuser("root")).post(
        reverse("admin:reststroke_call_accept", args=[gone.pk]),
        {"fingerprint": gone.fingerprint},
    )
    assert response.status_code == 404
    assert pks(Call) == set()
    assert pks(AuditEntry) == set()
