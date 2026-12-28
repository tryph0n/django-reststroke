"""The French texts of the demo follow its typography.

That the catalog follows the marked texts is checked by
scripts/translations.sh, in the CI and in a hook.
"""

from demo_catalog import compiled_catalog
from test_demo_apostrophe import STRAIGHT_ELISION
from test_demo_spaces import ORDINARY_SPACE

# The key of a text with a context is "<context>\x04<text>". These texts keep
# their ordinary spaces: a page shows a no-break space of stored text as \u00a0,
# and a script reads a log line or a tool answer word for word.
ORDINARY_SPACES = tuple(
    f"{context}\x04" for context in ("stored text", "log line", "tool answer")
)


def test_the_french_texts_follow_the_typography_of_the_demo():
    catalog = compiled_catalog()

    assert [
        t
        for key, t in catalog.items()
        if STRAIGHT_ELISION.search(t)
        or (ORDINARY_SPACE.search(t) and not key.startswith(ORDINARY_SPACES))
    ] == []
