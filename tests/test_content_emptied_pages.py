from audit_purge_rows import NOW
from django.urls import reverse
from test_content_emptying import filled
from tools import client_of, staff

from reststroke.content_emptying import empty_content
from reststroke.statuses import CallStatus


def test_the_admin_page_of_an_emptied_call_says_it_was_emptied(world):
    call = filled(world, CallStatus.REFUSED)
    viewer = client_of(staff("viewer", ("view_call", "view_decision")))
    url = reverse("admin:reststroke_call_change", args=[call.pk])
    before = viewer.get(url).content.decode()
    empty_content(0, now=NOW)
    after = viewer.get(url).content.decode()

    assert "il n’a pas été envoyé vide" not in before
    assert "a@b.example" in before
    assert after.count("il n’a pas été envoyé vide") == 5
    assert "a@b.example" not in after
    assert "Vidé\u00a0: le contenu a été vidé" in after
    assert "\\u00a0" not in after
