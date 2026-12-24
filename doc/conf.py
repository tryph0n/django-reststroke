"""Sphinx settings of the reststroke site (built from doc/)."""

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
