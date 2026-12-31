"""The help page of the inbox is gone: its old address and the block of its link."""

import pytest
from django.template import engines
from django.test import RequestFactory
from django.urls import reverse
from tools import client_of, person

pytestmark = pytest.mark.django_db


def test_the_old_address_of_the_help_leads_to_the_first_page_of_the_inbox():
    response = client_of(person("nobody")).get("/inbox/help/?kind=billing")

    assert response.status_code == 301
    assert response["Location"] == reverse("reststroke_inbox:list") + "?kind=billing"


def test_a_page_has_no_link_to_help_but_shows_the_link_that_a_host_puts_in_its_block():
    request = RequestFactory().get("/inbox/")
    request.user = person("nobody")
    plain = engines["django"].from_string('{% extends "reststroke/base.html" %}')
    host = engines["django"].from_string(
        '{% extends "reststroke/base.html" %}'
        '{% block help %}<a href="/guide/">Guide</a>{% endblock %}'
    )

    assert "/help/" not in plain.render({"tabs": []}, request)
    assert '<a href="/guide/">Guide</a>' in host.render({"tabs": []}, request)
