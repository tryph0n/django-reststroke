import ast
import re
from pathlib import Path

import pytest
from django.template import engines
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import translation
from inbox_helpers import arrive
from requesters import make_known
from tools import client_of, person, search_tool

import reststroke
from reststroke.models import Decision

PACKAGE = Path(reststroke.__file__).parent
TEMPLATES = sorted((PACKAGE / "templates").rglob("*.html"))
SHEET = PACKAGE / "static" / "reststroke" / "reststroke.css"

SCRIPT = PACKAGE / "static" / "reststroke" / "refresh.js"
SCRIPT_TEMPLATE = PACKAGE / "templates" / "reststroke" / "refresh.html"
SCRIPT_ELEMENT = (
    """<script src="{% static 'reststroke/refresh.js' %}" defer></script>"""
)

CSP_BLOCKED = {
    "style element": r"<style\b",
    "style attribute": r"\sstyle\s*=",
    "script element": r"<script\b",
    "event handler attribute": r"\son[a-z]+\s*=",
}


def python_html():
    """Return the first argument of each format_html and mark_safe call, joined.

    Fails when there is no such call, or when a first argument is not a string
    literal: markup that the guard cannot read would pass on any markup.
    """
    literals = []
    for source in sorted(PACKAGE.rglob("*.py")):
        for node in ast.walk(ast.parse(source.read_text())):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "id", getattr(node.func, "attr", None))
            if name not in ("format_html", "mark_safe"):
                continue
            first = node.args[0] if node.args else None
            where = f"{source.name} line {node.lineno}"
            assert isinstance(first, ast.Constant), where
            assert isinstance(first.value, str), where
            literals.append(first.value)
    assert literals, "no call to format_html or mark_safe found"
    return "\n".join(literals)


def inbox_page(**settings):
    user = person("decider")
    client = Client()
    client.force_login(user)
    with override_settings(**settings), translation.override("en"):
        return client.get(reverse("reststroke_inbox:mine")).content.decode()


@pytest.mark.parametrize(
    "template",
    [*TEMPLATES, PACKAGE],
    ids=lambda path: (
        "python" if path == PACKAGE else str(path.relative_to(PACKAGE / "templates"))
    ),
)
def test_no_template_holds_what_a_strict_csp_blocks(template):
    """The one script element of the package is the one of ADR-008."""
    text = python_html() if template == PACKAGE else template.read_text()
    if template == SCRIPT_TEMPLATE:
        assert SCRIPT_ELEMENT in text
        text = text.replace(SCRIPT_ELEMENT, "", 1)
    found = [
        name
        for name, pattern in CSP_BLOCKED.items()
        if re.search(pattern, text, re.IGNORECASE)
    ]
    assert found == []


def test_the_script_writes_no_markup_no_style_and_runs_no_code_from_a_string():
    blocked = (
        r"\beval\b|\bFunction\b|(inner|outer)HTML|insertAdjacentHTML|setHTMLUnsafe"
        r"|document\.write|createContextualFragment|srcdoc|\.style\b|cssText"
        r"|setAttribute|createElement|\bimport\b|https?:"
        r"|set(Timeout|Interval)\(\s*[\"'`]"
    )
    assert re.search(blocked, SCRIPT.read_text()) is None


@pytest.mark.django_db
def test_the_header_shows_sign_out_as_a_post_form_when_the_host_has_a_logout_url():
    page = inbox_page()

    assert re.search(r'<form method="post" action="/accounts/logout/">', page)
    assert "Sign out" in page


@pytest.mark.django_db
def test_the_header_shows_no_sign_out_when_the_host_has_no_logout_url():
    page = inbox_page(ROOT_URLCONF="inbox_no_logout_urls")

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


@pytest.mark.django_db
@pytest.mark.parametrize("page", ["list", "decided", "mine"])
def test_each_list_table_scrolls_in_a_named_box_that_the_keyboard_reaches(page):
    tool = search_tool()
    known = make_known(tool, call_right=False)
    decider = person("decider", tool)
    call = arrive()
    Decision.objects.create(
        call=call, outcome=Decision.Outcome.ACCEPTED, decided_by=decider
    )
    arrive()
    user = known if page == "mine" else decider
    with translation.override("en"):
        html = client_of(user).get(reverse(f"reststroke_inbox:{page}")).content.decode()

    boxes = re.findall(
        r'<div class="reststroke-table-box" role="region" aria-labelledby="([^"]+)" tabindex="0">\s*<table',
        html,
    )
    assert len(boxes) == html.count("<table")
    assert boxes
    assert all(f'id="{name}"' in html for name in boxes)
