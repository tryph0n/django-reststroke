import ast
import re
from pathlib import Path

import pytest
from django.core.management import call_command
from django.template import engines
from django.template.loader import render_to_string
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
# Each page loads one of the two (ADR-006).
OLD_SHEET = PACKAGE / "static" / "reststroke" / "reststroke.css"
NEW_SHEET = PACKAGE / "static" / "reststroke" / "pages.css"
SHEETS = [OLD_SHEET, NEW_SHEET]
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
        return client.get(
            reverse("reststroke_inbox:follow_up_view", args=["mine"])
        ).content.decode()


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


# What a sheet may style with no scope, because CSS gives it none.
UNSCOPED = re.compile(r"@font-face|@view-transition|::view-transition-[a-z-]+\(.*\)")
# The names that a sheet defines for the whole page.
PAGE_NAMES = (
    r"@keyframes\s+([\w-]+)",
    r"@font-face\s*\{[^}]*?font-family:\s*[\"']?([\w -]+)",
    r"view-transition-name:\s*([\w-]+)",
    r"::view-transition-[a-z-]+\(([^()]*)\)",
)


# A colour that a value writes out, in place of a variable.
COLOUR = r"(?i)#[0-9a-f]{3,8}\b|\b(?:rgba?|hsla?|hwb|(?:ok)?(?:lab|lch)|color)\("
# The properties that take a colour.
COLOURED = (
    r"(?:^|;)\s*(?:[\w-]*color|background|border[\w-]*|outline|fill|stroke"
    r"|[\w-]*shadow|text-decoration)\s*:([^;]*)"
)
# The words of these properties that name no colour of the sheet: styles, then the
# colour of the text and the colours of the system.
NOT_OWN = (
    r"none|inherit|important|solid|dashed|dotted|underline|inset"
    r"|transparent|currentcolor|Canvas|CanvasText|GrayText|Highlight|HighlightText"
)


def own_colours(body):
    """Return each colour that a rule writes out, by value or by name.

    CSS has 148 names of colours, so a word counts as one when it is not in the
    shorter list of the other words.
    """
    values = " ".join(re.findall(COLOURED, body))
    words = re.findall(r"(?<![\w#.-])[A-Za-z][\w-]*(?![\w(-])", values)
    names = [word for word in words if not re.fullmatch(NOT_OWN, word)]
    return re.findall(COLOUR, body) + names


def rules(sheet):
    """Yield the (selectors, body) pairs of a sheet with no comment.

    The steps of a ``@keyframes`` are not selectors of the page.
    """
    sheet = re.sub(r"@keyframes[^{}]*\{(?:[^{}]*\{[^{}]*\})*\s*\}", "", sheet)
    for selectors, body in re.findall(r"([^{};]+)\{([^{}]*)\}", sheet):
        # A comma inside ":is(...)" does not end the selector.
        yield [s.strip() for s in re.split(r",(?![^()]*\))", selectors)], body


def faults(sheet):
    """Return what the sheet styles outside its scopes or names with no prefix."""
    sheet = re.sub(r"/\*.*?\*/", "", sheet, flags=re.DOTALL)
    found = [
        name
        for pattern in PAGE_NAMES
        for name in re.findall(pattern, sheet)
        if not name.startswith("reststroke-")
    ]
    for selectors, body in rules(sheet):
        # The browser reads the scroll padding on the root element only: a rule on it
        # names the page that it is for.
        selectors = [s.removeprefix("html:has(") for s in selectors]
        for selector in selectors:
            scoped = re.match(r"\.reststroke-(inbox|admin)(?![\w-])", selector)
            if not scoped and not UNSCOPED.fullmatch(selector):
                found.append(selector)
            found += re.findall(r"\.(?!reststroke-)[A-Za-z_][\w-]*", selector)
        found += re.findall(r"(?:^|;)\s*(--(?!reststroke-)[\w-]+)\s*:", body)
        admin = [s.startswith(".reststroke-admin") for s in selectors]
        if any(admin):
            found += own_colours(body)
        if all(admin):
            # A property may only take a variable of the admin.
            own = re.sub(
                r"--reststroke-[\w-]+:\s*var\(--(?!reststroke-)[\w-]+\)", "", body
            )
            found += re.findall(r"--reststroke-[\w-]+", own)
    return found


@pytest.mark.parametrize("sheet", SHEETS, ids=lambda path: path.name)
def test_each_sheet_keeps_its_names_and_scopes(sheet):
    assert faults(sheet.read_text()) == []


@pytest.mark.parametrize(
    ("css", "fault"),
    [
        ("h1 { margin: 0; }", "h1"),
        ("html:has(main) { margin: 0; }", "main)"),
        (".reststroke-inbox h1, button { margin: 0; }", "button"),
        ("@media print { a { color: red; } }", "a"),
        (".reststroke-inboxes h1 { margin: 0; }", ".reststroke-inboxes h1"),
        (".reststroke-inbox .slip { margin: 0; }", ".slip"),
        (".reststroke-inbox { --ink: red; }", "--ink"),
        ('@font-face { font-family: "Next"; }', "Next"),
        ("@keyframes leave { to { opacity: 0; } }", "leave"),
        (".reststroke-inbox h1 { view-transition-name: sheet; }", "sheet"),
        ("::view-transition-old(root) { animation: none; }", "root"),
        (".reststroke-admin h1 { --reststroke-ink: #333333; }", "--reststroke-ink"),
        (".reststroke-admin h1 { color: #333333; }", "#333333"),
        (".reststroke-inbox p, .reststroke-admin p { color: #ABCDEF; }", "#ABCDEF"),
        (".reststroke-admin h1 { border: 1px solid white; }", "white"),
    ],
    ids=[
        "element",
        "root element for another page",
        "second selector of a list",
        "selector in an at-rule",
        "longer class than the scope",
        "class",
        "custom property",
        "font",
        "keyframes",
        "view transition name",
        "view transition of the whole page",
        "admin property with its own colour",
        "admin rule with its own colour",
        "rule of the inbox and the admin with its own colour",
        "admin rule with a colour by its name",
    ],
)
def test_the_check_of_the_sheets_finds_a_missing_scope_or_prefix(css, fault):
    assert fault in faults(css)


def colours(theme):
    """Return the colours of the new sheet, by the name of their property."""
    sheet = NEW_SHEET.read_text()
    if theme == "no light-dark()":
        return dict(re.findall(r"--reststroke-([\w-]+): (#[0-9a-f]{6});", sheet))
    both = re.findall(
        r"--reststroke-([\w-]+): light-dark\((#[0-9a-f]{6}), (#[0-9a-f]{6})\);", sheet
    )
    return {name: dark if theme == "dark" else light for name, light, dark in both}


def contrast(one, other):
    """Return the contrast ratio of WCAG 2.2 between two ``#rrggbb`` colours."""

    def luminance(colour):
        channels = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [
            c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
            for c in channels
        ]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    dark, light = sorted((luminance(one), luminance(other)))
    return (light + 0.05) / (dark + 0.05)


@pytest.mark.parametrize("theme", ["light", "dark", "no light-dark()"])
def test_each_text_of_the_new_sheet_has_a_contrast_of_4_5_on_its_background(theme):
    texts = {
        "paper": ["ink", "ink-soft", "pen", "mark"],
        "desk": ["ink", "ink-soft", "pen"],
        "copy": ["copy-ink", "copy-soft"],
        "pen-soft": ["pen", "mark"],
        "pen": ["on-pen"],
        "ink": ["paper"],
    }
    colour = colours(theme)

    too_low = [
        f"{text} on {background}"
        for background, names in texts.items()
        for text in names
        if contrast(colour[text], colour[background]) < 4.5
    ]

    assert too_low == []


@pytest.mark.django_db
@override_settings(ROOT_URLCONF="new_sheet_urls")
def test_a_page_that_names_the_new_sheet_does_not_load_the_old_one(admin_client):
    html = admin_client.get("/new-sheet/inbox/").content.decode()

    assert re.findall(r'href="/static/reststroke/(\w+)\.css"', html) == ["pages"]


def test_the_files_that_the_sheets_name_are_in_the_package(tmp_path):
    """A manifest storage stops on a ``url()`` that leads to no file."""
    storage = {
        "BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"
    }
    with override_settings(
        STATIC_ROOT=tmp_path, STORAGES={"staticfiles": storage}, DEBUG=False
    ):
        call_command("collectstatic", interactive=False, verbosity=0)

    published = next((tmp_path / "reststroke").glob("pages.*.css")).read_text()
    assert len(re.findall(r'url\("fonts/[\w-]+\.[0-9a-f]+\.woff2"\)', published)) == 2


def test_each_step_of_a_call_has_its_own_drawing_that_a_screen_reader_skips():
    names = [
        "agent",
        "parcel",
        "person",
        "tool",
        "flag",
        "cross",
        "question",
        "clock",
        "rule",
        "gate",
    ]

    drawings = [
        render_to_string("reststroke/sign.html", {"name": name}) for name in names
    ]

    assert all("<path" in drawing for drawing in drawings)
    assert all('aria-hidden="true"' in drawing for drawing in drawings)
    assert len(set(drawings)) == len(names)


def package_names():
    """Return each class and each custom property that the package sets or styles.

    A class built from a value is its prefix, which ends with a dash.
    """
    css = "\n".join(sheet.read_text() for sheet in SHEETS)
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    names = set(re.findall(r"\.(reststroke-[\w-]*)", css))
    names |= set(re.findall(r"--reststroke-[\w-]+", css))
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
@pytest.mark.parametrize("page", ["decided", "mine"])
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
        response = client_of(user).get(
            reverse("reststroke_inbox:follow_up_view", args=[page])
        )
    html = response.content.decode()

    boxes = re.findall(
        r'<div class="reststroke-table-box" role="region" aria-labelledby="([^"]+)" tabindex="0">\s*<table',
        html,
    )
    assert len(boxes) == html.count("<table")
    assert boxes
    assert all(f'id="{name}"' in html for name in boxes)
