"""Sphinx settings of the reststroke site (built from doc/)."""

import tomllib
from pathlib import Path

project = "django-reststroke"
author = "tryph0n"
copyright = "tryph0n"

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


def setup(app):
    """Connect the hook that writes the version in the page."""
    app.connect("source-read", put_the_version)
