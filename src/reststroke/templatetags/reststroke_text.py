"""Template filters and tags that give a text to the pages."""

from django import template

from reststroke.pages.decision_view import approval_lines
from reststroke.utils.characters import show_hidden

register = template.Library()
register.simple_tag(approval_lines)


@register.filter
def visible(text: str) -> str:
    """Return the text with each hidden character as a visible escape.

    Use it on an agent name or a user name. It also works in the ``with`` part
    of ``blocktranslate``.
    """
    return show_hidden(str(text))
