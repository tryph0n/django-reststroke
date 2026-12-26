"""The French texts of the demo follow its typography.

That the catalog follows the marked texts is checked by
scripts/translations.sh, in the CI and in a hook.
"""

from demo_catalog import compiled_catalog
from test_demo_apostrophe import STRAIGHT_ELISION
from test_demo_spaces import ORDINARY_SPACE


def test_the_french_texts_follow_the_typography_of_the_demo():
    french = compiled_catalog().values()

    assert [
        t for t in french if STRAIGHT_ELISION.search(t) or ORDINARY_SPACE.search(t)
    ] == []
