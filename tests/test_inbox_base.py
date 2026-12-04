import re
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.template import engines
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import translation

import reststroke

PACKAGE = Path(reststroke.__file__).parent
TEMPLATES = sorted((PACKAGE / "templates").rglob("*.html"))
SHEET = PACKAGE / "static" / "reststroke" / "reststroke.css"

CSP_BLOCKED = {
    "style element": r"<style\b",
    "style attribute": r"\sstyle\s*=",
    "script element": r"<script\b",
    "event handler attribute": r"\son[a-z]+\s*=",
}


def inbox_page(**settings):
    user = get_user_model().objects.create_user("decider")
    client = Client()
    client.force_login(user)
    with override_settings(**settings), translation.override("en"):
        return client.get(reverse("reststroke_inbox:list")).content.decode()


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda path: path.name)
def test_no_template_holds_what_a_strict_csp_blocks(template):
    text = template.read_text()
    found = [
        name
        for name, pattern in CSP_BLOCKED.items()
        if re.search(pattern, text, re.IGNORECASE)
    ]
    assert found == []


@pytest.mark.django_db
def test_the_header_shows_sign_out_as_a_post_form_when_the_host_has_a_logout_url():
    page = inbox_page(ROOT_URLCONF="inbox_logout_urls")

    assert re.search(r'<form method="post" action="/logout/">', page)
    assert "Sign out" in page


@pytest.mark.django_db
def test_the_header_shows_no_sign_out_when_the_host_has_no_logout_url():
    page = inbox_page()

    assert "Sign out" not in page
    assert "Signed in: decider" in page


def test_the_base_template_renders_with_no_context_from_reststroke():
    template = engines["django"].from_string(
        '{% extends "reststroke/base.html" %}{% block content %}x{% endblock %}'
    )

    html = template.render({})

    assert '<main id="reststroke-main">' in html
    assert "Sign out" not in html


def rules(sheet):
    """Yield the (selectors, body) pairs of the sheet."""
    sheet = re.sub(r"/\*.*?\*/", "", sheet, flags=re.DOTALL)
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", sheet):
        yield [s.strip() for s in selectors.split(",")], body


def test_the_sheet_keeps_its_names_and_scopes():
    scopes = (".reststroke-inbox", ".reststroke-admin")
    for selectors, body in rules(SHEET.read_text()):
        for selector in selectors:
            assert selector.startswith(scopes), selector
            assert all(
                name.startswith("reststroke-")
                for name in re.findall(r"\.([A-Za-z_][\w-]*)", selector)
            ), selector
        assert all(
            name.startswith("--reststroke-")
            for name in re.findall(r"^\s*(--[\w-]+)\s*:", body, re.MULTILINE)
        ), body
        if all(s.startswith(".reststroke-admin") for s in selectors):
            assert not re.search(r"oklch\(|#[0-9a-f]{3}|rgb|--reststroke-", body), body
