from audit_purge_rows import NOW
from django.template.loader import render_to_string
from django.urls import reverse
from test_content_emptying import filled
from tools import client_of, staff

from reststroke.content_emptying import empty_content
from reststroke.models import Call
from reststroke.pages.decision_view import build_decision_view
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


def test_the_decision_page_of_an_emptied_call_says_it_was_emptied(world):
    call = filled(world, CallStatus.REFUSED)
    reader = world["alice"]

    def page():
        view = build_decision_view(Call.objects.get(pk=call.pk), reader)
        return view, render_to_string(
            "reststroke/decision_view.html", {"decision_view": view}
        )

    view, html = page()
    assert not view.content_emptied
    assert "Contenu vidé" not in html
    assert "il n’a pas été envoyé vide" not in html
    assert view.agent_rows[1][1] == "e"

    empty_content(0, now=NOW)
    view, html = page()
    assert view.content_emptied
    assert "Contenu vidé" in html
    assert (
        "<p>Vidé\u00a0: le contenu a été vidé, il n’a pas été envoyé vide.</p>" in html
    )
    assert "<p>Aucun argument.</p>" not in html
    assert (
        view.agent_rows[1][1]
        == "Vidé\u00a0: le contenu a été vidé, il n’a pas été envoyé vide."
    )
