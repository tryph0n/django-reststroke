import pytest
from django.urls import reverse
from test_admin_call_pages import make_call

from reststroke.models import AuditEntry

pytestmark = pytest.mark.django_db

LABELS = {
    "pending": "En attente",
    "accepted": "Accepté",
    "forwarded": "Transmis",
    "refused": "Refusé",
    "expired": "Expiré",
}


@pytest.fixture
def call():
    call = make_call()
    previous = ""
    for status in LABELS:
        AuditEntry.objects.create(call=call, old_status=previous, new_status=status)
        previous = status
    return call


def titled(label, code):
    return f'<span title="{code}">{label}</span>'


def test_the_list_of_entries_shows_each_status_as_its_label_with_the_code_as_tooltip(
    admin_client, call
):
    content = admin_client.get(
        reverse("admin:reststroke_auditentry_changelist")
    ).content.decode()
    for code, label in LABELS.items():
        assert titled(label, code) in content
    # Each status shows twice as a new status or as an old status, but the
    # first entry has no old status and the last status is never an old one.
    assert content.count(titled("En attente", "pending")) == 2
    assert content.count(titled("Expiré", "expired")) == 1
    assert ">pending<" not in content


def test_the_filter_of_the_list_gives_labels_and_keeps_the_address(admin_client, call):
    url = reverse("admin:reststroke_auditentry_changelist")
    response = admin_client.get(url)
    spec = next(
        s
        for s in response.context["cl"].filter_specs
        if s.parameter_name == "new_status"
    )
    choices = [str(c["display"]) for c in spec.choices(response.context["cl"])]
    assert choices[1:] == sorted(LABELS.values())
    kept = admin_client.get(url, {"new_status": "refused"}).context["cl"].result_list
    assert [e.new_status for e in kept] == ["refused"]


def test_both_columns_still_sort_on_the_stored_status(admin_client, call):
    url = reverse("admin:reststroke_auditentry_changelist")
    columns = list(admin_client.get(url).context["cl"].list_display)
    new, old = columns.index("shown_new_status"), columns.index("shown_old_status")
    for position, field in ((new, "new_status"), (old, "old_status")):
        result = admin_client.get(url, {"o": str(position)}).context["cl"].result_list
        assert [getattr(e, field) for e in result] == sorted(
            getattr(e, field) for e in result
        )


def test_the_page_of_an_entry_and_the_audit_table_of_a_call_show_the_labels(
    admin_client, call
):
    entry = AuditEntry.objects.get(new_status="forwarded")
    page = admin_client.get(
        reverse("admin:reststroke_auditentry_change", args=[entry.pk])
    ).content.decode()
    assert titled("Transmis", "forwarded") in page
    assert titled("Accepté", "accepted") in page
    table = admin_client.get(
        reverse("admin:reststroke_call_change", args=[call.pk])
    ).content.decode()
    for code, label in LABELS.items():
        assert titled(label, code) in table


def test_a_new_call_has_no_old_status_and_a_status_with_no_label_shows_as_it_is(
    admin_client,
):
    call = make_call()
    AuditEntry.objects.create(call=call, old_status="", new_status="mystery")
    content = admin_client.get(
        reverse("admin:reststroke_auditentry_changelist")
    ).content.decode()
    assert 'title="mystery"' not in content
    assert 'title=""' not in content
    assert "mystery" in content


def test_the_list_shows_the_statuses_and_the_reason_right_after_the_call(
    admin_client, call
):
    url = reverse("admin:reststroke_auditentry_changelist")
    columns = list(admin_client.get(url).context["cl"].list_display)

    start = columns.index("created_at") + 2  # after the name, the date and the call
    assert columns[start : start + 3] == [
        "shown_old_status",
        "shown_new_status",
        "shown_reason_code",
    ]
