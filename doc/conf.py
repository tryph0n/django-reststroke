"""Sphinx settings of the reststroke site (built from doc/)."""

import re
import tomllib
from html import escape
from pathlib import Path

from babel.messages.pofile import read_po
from docutils import nodes
from sphinx.util.docutils import SphinxDirective

project = "django-reststroke"
author = "Samy SAAD"
copyright = "Samy SAAD"

extensions = [
    "myst_parser",
    "sphinx.ext.napoleon",
    "autoapi.extension",
    "sphinx_design",
    "sphinx_copybutton",
]

exclude_patterns = ["_build"]

# Anchors for the headings down to level 3, so that a page can link to a
# section of an ADR.
myst_heading_anchors = 3
# The ":::" form of a directive, used for dropdowns, tabs and cards.
myst_enable_extensions = ["colon_fence"]
# The copy button copies the command, not the prompt of a console block nor its
# output lines.
copybutton_exclude = ".linenos, .gp, .go"
html_theme = "furo"
# The directive "clip" plays the files of this folder. Sphinx copies no file
# that only a <video> element names.
html_static_path = ["clips"]
html_css_files = ["clip.css"]

# The reference reads src/reststroke without importing it, so the build needs
# neither Django nor its settings. The default of autoapi_ignore skips the
# migrations; keep it (a new value here would drop that default).
autoapi_dirs = ["../src/reststroke"]
autoapi_root = "api"
autoapi_keep_files = False

# Render the "Attributes:" section as fields, not as attribute entries: autoapi
# already lists each attribute that __init__ sets, and a second entry for the
# same name is a duplicate warning.
napoleon_use_ivar = True

# The version of the release, read from the one file that a release changes.
# The installed package is not used: Read the Docs does not install it.
pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
project_version = tomllib.loads(pyproject.read_text())["project"]["version"]


def put_the_version(app, docname, source):
    """Write the version in the page that gets the folder of the release.

    MyST applies no substitution in a code block, so the page holds the text
    ``{{ version }}`` and this hook replaces it before the parse.
    """
    if docname == "getting-started/start-without-django":
        source[0] = source[0].replace("{{ version }}", project_version)


FRENCH_CATALOG = (
    Path(__file__).resolve().parent.parent
    / "src/reststroke/locale/fr/LC_MESSAGES/django.po"
)
VARIABLE = re.compile(r"%\(\w+\)s|\{\w+\}")


class FrenchLabels(SphinxDirective):
    """Write a table of English labels with their French text from the catalog.

    Each line of the content is a label as the catalog has it, or the same with
    its first letter in capital (Django shows a field name in capital). When
    the catalog has two French texts for a label, a line ``label :: context``
    picks one by its context or by the msgid that it names (a field name has a
    lower-case msgid). A variable shows as "...". The directive fails, and
    names the line, when the catalog holds no French text for it, or two and
    the line does not pick one.
    """

    has_content = True

    def run(self):
        """Return the table of the labels of the content."""
        self.env.note_dependency(str(FRENCH_CATALOG))
        rows = [self.french_row(line) for line in self.content if line.strip()]
        table = nodes.table()
        group = nodes.tgroup(cols=2)
        table += group
        for _ in range(2):
            group += nodes.colspec(colwidth=1)
        head = nodes.thead()
        group += head
        head += self.row("English", "French")
        body = nodes.tbody()
        group += body
        for english, french in rows:
            body += self.row(english, french)
        return [table]

    @staticmethod
    def row(*texts):
        """Return a table row with one text in each cell."""
        row = nodes.row()
        for text in texts:
            row += nodes.entry("", nodes.paragraph("", text))
        return row

    def french_row(self, line):
        """Return the label and its French text, or fail with the label."""
        label, _, pick = line.partition(" :: ")
        label, pick = label.strip(), pick.strip()
        found = set()
        for message in french_catalog():
            if pick and pick not in (message.context, message.id):
                continue
            text = message.string
            if message.id == label:
                found.add(text)
            elif message.id == label[:1].lower() + label[1:]:
                found.add(text[:1].upper() + text[1:])
        if len(found) != 1:
            reason = "has no French text" if not found else "has two French texts"
            raise self.error(f'French labels: "{line.strip()}" {reason} in the catalog')
        return (
            VARIABLE.sub("...", label),
            VARIABLE.sub("...", found.pop()),
        )


def french_catalog():
    """Return the messages of the French catalog that hold a text, not fuzzy."""
    with FRENCH_CATALOG.open("rb") as catalog:
        return [
            message
            for message in read_po(catalog, locale="fr")
            if message.id and not message.fuzzy and message.string
        ]


CLIPS = Path(__file__).resolve().parent / "clips"
CLIP = """\
<video id="clip" controls preload="metadata" aria-label="{label}">
<source src="{narrow}" type="video/mp4" media="(max-width: 47.99em)">
<source src="{wide}" type="video/mp4">
<a href="{narrow}">Download the clip (MP4)</a>
</video>
"""


class Clip(SphinxDirective):
    """Play a clip of ``doc/clips/`` with its controls (rule 21 of "Write the docs").

    The argument is the name of the clip, without suffix. Two MP4 files
    hold it: ``<name>.narrow.mp4`` for a phone and ``<name>.wide.mp4`` for a
    computer. The narrow source comes first and has a ``media`` condition,
    the width of Furo's narrow layout (under 48em). The wide source has
    none, so the browser takes the narrow file under 48em and the wide one
    otherwise, with no gap. A browser that ignores ``media`` plays the first
    source, the narrow one. ``clips/clip.css`` sets the size of the video.
    The content is one sentence for a person who cannot see the clip. A page
    has one clip at most, so its anchor is always ``#clip``. The directive
    fails when a file is missing: the build does not check the file that a
    <video> element names.
    """

    required_arguments = 1
    has_content = True

    def run(self):
        """Return the <video> element."""
        self.assert_has_content()
        names = {kind: f"{self.arguments[0]}.{kind}.mp4" for kind in ("narrow", "wide")}
        for name in names.values():
            self.env.note_dependency(str(CLIPS / name))
            if not (CLIPS / name).is_file():
                raise self.error(f"Clip: doc/clips/{name} does not exist")
        prefix = f"{'../' * self.env.docname.count('/')}_static/"
        label = f"Clip with no sound: {' '.join(self.content)} The text under it says what it shows."
        html = CLIP.format(
            label=escape(label),
            narrow=prefix + names["narrow"],
            wide=prefix + names["wide"],
        )
        return [nodes.raw("", html, format="html")]


def setup(app):
    """Connect the hook that writes the version, and the two directives."""
    app.connect("source-read", put_the_version)
    app.add_directive("french-labels", FrenchLabels)
    app.add_directive("clip", Clip)
