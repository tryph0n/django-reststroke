"""The recipe of the sign-in ways page that binds the whole admin, written from the page.

The tests write the Python blocks of step 6 as the files that they name and
import them, so a change that breaks the recipe fails the tests that use it. A
project applies the recipe with its ``AdminConfig``, which Django reads once at
the start; ``apply_recipe()`` swaps the class of the default admin site for the
class that the ``AdminConfig`` of the recipe names.
"""

import re
import sys
from contextlib import contextmanager
from importlib import import_module
from pathlib import Path

from django.contrib import admin
from django.contrib.admin.apps import AdminConfig
from django.utils.module_loading import import_string

PAGE = Path(__file__).resolve().parents[1] / "doc" / "how-to" / "person-sign-in-ways.md"
HEADING = "## 6. Optional: bind the whole admin\n"


def write_recipe(folder):
    """Write each Python block of the recipe to the file that its first line names.

    Returns:
        The dotted names of the modules, in the order of the page.
    """
    section = PAGE.read_text().split(HEADING)[1].split("\n## ")[0]
    names = []
    for block in re.findall(r"```python\n(.*?)```", section, re.DOTALL):
        path = folder / re.match(r"# (\S+\.py)\n", block)[1]
        path.parent.mkdir(exist_ok=True)
        path.write_text(block)
        names.append(".".join(path.relative_to(folder).with_suffix("").parts))
    return names


@contextmanager
def apply_recipe(folder, monkeypatch):
    """Make the default admin site the one of the recipe, until the block ends."""
    names = write_recipe(folder)
    monkeypatch.syspath_prepend(str(folder))
    config = next(
        value
        for name in names
        for value in vars(import_module(name)).values()
        if isinstance(value, type)
        and issubclass(value, AdminConfig)
        and value is not AdminConfig
    )
    monkeypatch.setattr(admin.site, "__class__", import_string(config.default_site))
    try:
        yield
    finally:
        package = names[0].split(".")[0]
        for name in [n for n in sys.modules if n.split(".")[0] == package]:
            del sys.modules[name]
