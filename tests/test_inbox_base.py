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
PUBLIC_API = Path(__file__).parent.parent / "doc" / "reference" / "public-api.md"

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
    assert "<form" not in html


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


def package_names():
    """Return each class and each custom property that the package sets or styles.

    A class built from a value is its prefix, which ends with a dash.
    """
    sheet = re.sub(r"/\*.*?\*/", "", SHEET.read_text(), flags=re.DOTALL)
    names = set(re.findall(r"\.(reststroke-[\w-]*)", sheet))
    names |= set(re.findall(r"--reststroke-[\w-]+", sheet))
    html = "\n".join([*(t.read_text() for t in TEMPLATES), python_html()])
    for value in [
        *re.findall(r'class="([^"]*)"', html),
        *re.findall(r"{% block bodyclass %}(.*?){% endblock %}", html),
    ]:
        names |= set(re.findall(r"reststroke-[\w-]*", value))
    script = SCRIPT.read_text()
    names |= set(re.findall(r"\.(reststroke-[\w-]*)", script))
    names |= set(re.findall(r"`(reststroke-[\w-]*)\$\{", script))
    return without_values_of_patterns(names)


def without_values_of_patterns(names):
    prefixes = {name for name in names if name.endswith("-")}
    return {
        name
        for name in names
        if not any(name != prefix and name.startswith(prefix) for prefix in prefixes)
    }


def public_api_section():
    page = PUBLIC_API.read_text()
    return re.search(
        r"^## Templates and style sheet\n(.*?)(?=^## )", page, re.DOTALL | re.MULTILINE
    ).group(1)


def test_the_page_public_api_lists_each_css_name_and_only_those():
    listed = set(re.findall(r"`\.?((?:--)?reststroke-[\w<>-]*)`", public_api_section()))
    listed = without_values_of_patterns({re.sub(r"<[^>]*>", "", n) for n in listed})
    names = package_names()

    assert sorted(names - listed) == []
    assert sorted(listed - names) == []


def test_the_page_public_api_lists_each_block_of_the_base_template_and_only_those():
    template = (PACKAGE / "templates" / "reststroke" / "base.html").read_text()
    blocks = set(re.findall(r"{% block (\w+) %}", template))
    section = public_api_section()
    part = re.search(
        r"^### Blocks of .*?\n(.*?)(?=^### )", section, re.DOTALL | re.MULTILINE
    )

    listed = set(re.findall(r"^- `(\w+)`:", part.group(1), re.MULTILINE))

    assert sorted(blocks - listed) == []
    assert sorted(listed - blocks) == []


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
